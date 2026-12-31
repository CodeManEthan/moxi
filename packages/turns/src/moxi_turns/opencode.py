"""Launch an OpenCode session behind a turns endpoint. Experimental, as in comms.

``launch`` owns one `opencode serve` (`opencode_server`) on loopback with a per-launch
password, one OpenCode session it creates, and that server's event stream. The host is
the endpoint: one process, the same socket protocol.

**Posting.** A delivery is posted with `POST /session/:id/prompt_async` under a message
id the host mints, and only into an idle session, read from `GET /session/status`
immediately before each post (a 200 whose JSON has no entry for the session, or an entry
that says idle). OpenCode has one loop per session: a prompt posted while a turn runs is
taken at that turn's next step, and the running turn's own reply is never written. So
`can` holds no `steer`, and the core holds a `deliver` made during a turn until it ends.
That status read is where a start takes effect: the ledger re-check
(`entering`) runs first, then the status read, and a busy session refuses the start
`busy-turn`. A deliver that meets a busy session waits for the next idle and is posted
then. Before a delivery is posted the host asks the `prompt` listeners and puts their
context before the delivery's text in the same post, separated by a blank line.

**The stop walk.** At each idle of the session's main loop the host asks
`endpoint.on_stop` before it ends the turn. The endpoint checks a reporting child,
asks the `stop` listeners, then asks the stop handler; a listener answer holds only
the first idle, while the handler may answer a later one. `stop_hook_active` is true
when this idle ends a turn the host already held once. OpenCode has neither background
tasks nor crons, so the host supplies an empty `task_types` and `crons` 0 at each ask.
A non-empty answer is posted
into the idle session as one prompt, under a message id the host mints and records as
part of the same turn, and the turn stays open. Each idle is held at most once, by one
post that carries every answer given for it. One idle is asked once, whichever thread
meets it. A post that fails ends the turn as if nothing held it, logged. A held post
that had no answer keeps the turn open until a reconcile reads the session's messages:
one the server took holds the turn, and one it never took ends the turn as if nothing
held it. A held post the server answered while its loop has not resumed yet also holds
the turn: an idle read in between ends nothing.

**Following `/new`.** While a window runs, a top-level session the window starts is
followed: an open turn ends `aborted`, a delivery posted into the old session and not
yet tied reads `Lost`, the host's session names the new session, `Ready(clear)` names
it, and the host's session tree is rooted at the new session from then on. A session
the host created itself is never followed this way.

**Clear.** `clear` runs on a thread of its own, as `compact` does: the ledger re-check,
then the status read, and a busy session refuses it `busy-turn`. The host marks its
own create in flight, creates a session (`POST /session`) and, with a window, asks
the window to show it (`POST /tui/select-session`); while the mark stands, a top-level
`session.created` is noted, not followed. Once the server took that ask (a 2xx), or
with no window, the host follows the new session as above, raises one `Ready(clear)`
with its id and settles `ran` with it; a noted session another than its own (a
window's `/new` during the create) is followed after. A create that fails settles
`failed`. An ask the server refused or left unanswered settles `failed` naming the
window: the host stays on the old session, which the window still shows, and sends
nothing further to either session; the new, empty session stays in OpenCode's
database. On OpenCode 2 no route asks a window to show another session: the host
follows the new session, takes what it put in the old one's inbox out, and asks the
window to `move` (`opencode_host.OpenCodeWindow.move`), which closes it and opens it
again on the new session; that close is the host's own and doesn't end the session.

**Compaction.** `compact` posts `POST /session/:id/summarize` with the model of the
session's last assistant message, or the launch's `model` option; with neither it fails
("no model known yet"). Like a start, it runs on a thread of its own: the ledger re-check
(`command_entering`), then the status read just before the post. A server without the
route refuses it `unsupported`: OpenCode 1.18.34 answers an unknown route with its web
page (a 2xx whose body is not JSON), an older one with a plain 404. A 404 whose JSON body
is OpenCode's `NotFoundError` is the session gone, not the route: the command fails and
the endpoint ends, as when the session's messages read 404. The server's
`session.compacted` raises
`Ready(compact)`, which settles it in the core. OpenCode has no `exit` and no
background shells to stop. On OpenCode 2 it posts `POST /api/session/:id/compact {}`,
which needs no model; `session.compaction.ended` raises `Ready(compact)` and
`session.compaction.failed` settles the command failed with OpenCode's words. A server
whose description has no compact route offers no `compact`.

**The tie.** A turn is one run of the session's loop, from its busy status to its idle.
Its turn id is the id of the user message that opened it (the host's message id for a
delivery's turn), or a host-minted id when the loop started with no new user message.
The delivery that took a turn is the one whose message id comes back as the parent of
an assistant message. Where the turn starts before that reply is seen, the endpoint holds
its events until the tie is decided (`turn_started(…, held=True)`); an idle with no reply
to the posted message releases the turn as the person's and the delivery reads
`Lost("untied: …")`.

**Outcomes.** An idle ends the turn. Its outcome comes from the turn's last assistant
message: `aborted` for `MessageAbortedError` (Esc in a window), `error` for any other
error or a `session.error` during the turn, `error` when the turn wrote no assistant
message or its `finish` is `error`, `refusal` when its `finish` is `content-filter`, and
`answer` otherwise. A server that dies ends its open turn `error`.

**Supervision.** A server that exits is started again on the same config and the same
session, a cut or silent stream is opened again, and a post that had no answer, or
that a dead server took with no user message seen, is reconciled against the session's
messages, each on comms' backoff (0.5 s doubling to
30 s, 20 % jitter, reset by a success). While no stream is open and reconciled, a
handed delivery waits in the host and goes in once it is; the core's `PENDING_TTL_S`
bounds the wait. A post the server refuses in a way a retry cannot fix (a 4xx) refuses
that delivery `gone` and ends the endpoint with the server's answer.

**At a tool call.** The host serves a hook server on `moxi.ipc`
(`codex_hooks.IpcHookServer`, named beside the endpoint, OpenCode's answer form) and
names it in the server's environment (`opencode_plugin.HOST_ENV`). turns' plugin, in
every OpenCode run's plugin folder, sends each call to it through the ping before the
call runs and after: before, the host judges the call by its guard table (`pre_tool`)
and a refusal is thrown; after, it asks the `after-tool` rows (`post_tool`), and their
text is appended to the tool's output (on OpenCode 2, to the content of the call's
result, by the plugin's `execute.after` hook), which the model reads. It answers only
for its own session and that session's child sessions (subagents the stream announced,
`owns_session`); for any other session the ping judges the call as the guards-only ping
does. The floor gates the session's own calls only: its context is the last
`message.updated` of its own assistant messages that gave a positive `tokens.input +
tokens.cache.read + tokens.cache.write` (a message being written reports zeros), and a
row is skipped while that is below its floor; before the first reading no row is
skipped. A subagent's call reaches every row. The points (`tool_points`) are read from
the placed plugin (`opencode_plugin.points`), and logged at each server start. A host
whose hook server can't be served runs on, logged, with the plugin guards-only.

**Start context.** The listeners' context at `Ready(startup)` goes before the first
delivery the host posts, separated by a blank line, once. At any other `Ready` (a
clear, a followed `/new`, a compaction) a non-empty answer goes into the session at
once, when it is idle: one prompt with `noReply` and one `synthetic` text part, under a
message id the host mints and keeps as its own, so no loop runs, no turn opens and no
turn takes the id. A busy session, or a post that fails, keeps the answer as start
context for the next delivery. On OpenCode 2 that answer goes into the idle session's
inbox as one synthetic item (`POST /api/session/:id/synthetic`, `steer`, `resume:
false`) under a marked id: it starts nothing, opens no turn, and goes in with the next
prompt the person types. A busy session leaves it due until the execution has ended.
The sweep keeps that item while this host is the one that put it there; when a
delivery of the host's comes first, the item is taken out of the inbox and its text
goes in front of the delivery's.

**The version.** Before each server start the host reads `opencode --version` and picks
its wire (`opencode_wire`) by the major number: 1 or 2. A version that can't be read, and
any other major, is refused before a server starts, with the way on; so is a major that
changed since the session's first start, which ends the session. A server that ends
before it listens fails the launch with the last lines it printed, the host's password
masked.

**The report.** On OpenCode 1, after each server start the host asks OpenCode, under the
server's environment and in its directory, where its database is (`opencode db path`)
and its merged config (`opencode debug config`), each within `READ_TIMEOUT_S`. On
OpenCode 2 it asks neither, since `db path` is gone and `debug config` starts a
background service that stays: the database is the `db` line of `opencode debug paths`,
and the default agent and its model come from the server's own `GET /api/agent` and
`GET /api/config` (`opencode_wire.agent_model_2`). There it also names its store
(`cache_store`, "opencode-2"). `cache_source` is the path and `agent_model` the default
agent's model (`default_agent_model` on 1); the `session` answer carries each that was
read, and a read that failed leaves its key out, logged in one line: it never stops a
start.

**The prompt box.** OpenCode has no route that reads a window's prompt, so `live()`
reports the box unread (`box` None) and `draft` True while a window is open: turns
then holds every command and every delivery that refuses a draft. With no window there
is no box, and `draft` is False.

**The session.** A launch creates a session, or with `resume` loads the one it names
(`GET /session/:id`), or with `fork` forks the one it names (`POST /session/:id/fork`)
and hosts the new copy. A server started again later reloads the same session. That
request is the first a server takes, and OpenCode may install its plugins' packages
before it answers it, so it is waited for while the server runs, up to
`FIRST_START_WAIT_S`, not the 10 s of every other request; once it has taken
`FIRST_START_SAY_S` the host says in its terminal what it waits for.

**Permission asks.** With `asks` set, the host answers every permission ask of its
session and of the child sessions the stream announced, as `opencode run` does:
`reject`, or `once` (`opencode run --auto`), with `POST /permission/:id/reply`; and it
rejects their questions (`POST /question/:id/reject`), which `opencode run` denies.
Each answer is logged. An ask the stream brings is answered on a thread of its own, and
each reconcile reads the server's open asks (`GET /permission`, `GET /question`) and
answers those the stream missed, so none is left waiting. Without `asks` the host
answers none: they wait for a client, a window's person.

**Options**. `options` is OpenCode's config object. The host lays it, unread,
into the server's `OPENCODE_CONFIG_CONTENT` at every server start, a restart's included.
turns owns `instructions`: the host writes the `instructions` text to a file in the
endpoint's directory and names it there, so a mapping that names `instructions` is
refused with `ValueError` before anything starts, and so is one turns cannot serialize.
The environment variables the host sets on the server (`OPENCODE_SERVER_PASSWORD`,
`OPENCODE_CONFIG_CONTENT`) are turns' too: `env` may not name them, and the inherited
environment's copies are dropped.
"""

from __future__ import annotations

import atexit
import contextlib
import json
import logging
import os
import random
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import NamedTuple

from moxi import doctor as moxi_doctor

from . import client as turns_client
from . import protocol
from .doctor import MODULE
from .endpoint import EXPIRED, Endpoint
from .harness import CommandRequest, Delivery, Harness, Live
from .opencode_server import EventStream, Http, NoAnswer, Server, Unreachable
from .opencode_wire import Wire1, agent_model_2, database_of
from .opencode_wire import context_of as _context_of
from .results import Agent, Agents, Failed, Ran, Refused, StopFacts

log = logging.getLogger("moxi.turns.opencode")

#: The host is experimental, as comms' OpenCode launcher is.
EXPERIMENTAL = True
BINARY = "opencode"
#: Where OpenCode's installer puts the binary when it is not on PATH.
INSTALL_DIR = Path("~/.opencode/bin")
#: The newest OpenCode 2 turns' host was tried on; a newer 2.x runs all the same.
NEWEST_TRIED = "2.7.0"
#: How to install an OpenCode 1.x.
_OPENCODE_INSTALL = ["npm", "install", "-g", "opencode-ai@1"]
INSTALL_1X = " ".join(_OPENCODE_INSTALL)
#: How to install an OpenCode 2.x, the way on from a version the host refuses.
_OPENCODE_INSTALL_2 = ["npm", "install", "-g", "@opencode/cli@2"]
INSTALL_2X = " ".join(_OPENCODE_INSTALL_2)
#: Seconds `opencode --version` may take.
VERSION_TIMEOUT_S = 10.0
#: The longest the host's own stop waits to take its mail out of the inbox.
CLOSE_WAIT = 2.0
#: The top-level config keys turns owns.
OWNED_OPTIONS = frozenset({"instructions"})
#: The server environment variables turns owns.
OWNED_ENV = frozenset({"MOXI_TURNS_OPENCODE_HOST", "OPENCODE_CONFIG_CONTENT",
                       "OPENCODE_SERVER_PASSWORD"})
#: The most a host's judge runs, in milliseconds: the ping's wall less a margin each for
#: the host's answer and the ping's own.
JUDGE_CAP_MS = 6000
#: How a host answers its session's permission asks: `reject`, as `opencode run` does,
#: or `once`, as `opencode run --auto` does.
ASK_ANSWERS = (
    "once",
    "reject",
)
#: The permission keys of OpenCode's config (`permission`), each a kind of act a session
#: may ask leave for before it runs one.
PERMISSION_KEYS = (
    "bash",
    "doom_loop",
    "edit",
    "external_directory",
    "glob",
    "grep",
    "list",
    "lsp",
    "question",
    "read",
    "skill",
    "task",
    "todowrite",
    "webfetch",
    "websearch",
)
#: The event that brings a permission ask, and the one that brings a question.
PERMISSION_ASKED = "permission.asked"
QUESTION_ASKED = "question.asked"
#: How many answered asks the host remembers, so the stream and a reconcile answer
#: each once.
ASKS_REMEMBERED = 1024
#: The file in the endpoint's directory that carries `instructions`.
INSTRUCTIONS_FILE = protocol.INSTRUCTIONS
#: The `error.name` of an assistant message whose turn was aborted (a window's Esc).
ABORTED = "MessageAbortedError"
#: Seconds before a post the server answered with a 5xx or 429 is tried again.
FLUSH_RETRY = 1.0
#: The supervisor's poll; it notices a lost server or stream, it does not pace retries.
SUPERVISE_POLL = 0.5
RECONNECT_WAIT = 0.5
BACKOFF_MAX = 30.0
BACKOFF_FACTOR = 2.0
BACKOFF_JITTER = 0.2
#: The longest a waiting delivery sleeps before it looks at the host again.
WAIT_STEP = 1.0
#: The longest an OpenCode 2 host waits for `GET /api/plugin` to show turns' guards
#: active before its first post, in seconds.
GUARDS_WAIT = 20.0
#: What a headless OpenCode 2 host answers a refused permission and a deleted form with,
#: so the model goes on instead of the turn being interrupted.
NOBODY = "Nobody is at this session to answer; go on without it."
#: The added sentence of a `--resume` OpenCode 2 doesn't know.
UNKNOWN_ON_2 = "OpenCode 2 may not know a session started on OpenCode 1"
#: How many pages of a session's messages, newest first, an OpenCode 2 host reads to
#: find one of its own ids.
MESSAGE_PAGES = 10
#: How many times an OpenCode 2 host posts one of its items again without a 2xx, and
#: tries to delete an item it gave up, before it ends the item as lost.
REPOSTS = 3
#: How many times a reconcile reads again when the stream spoke of the session during
#: its reads, before the stream's word stands for what can age.
RECONCILE_READS = 3
#: How long the host waits for `summarize` to answer, in seconds: the server may answer
#: only once the compaction has run. The core's own bound settles a command first.
SUMMARIZE_WAIT = 330.0
#: Seconds each of the host's report reads (`opencode db path`, `opencode debug config`)
#: may take.
READ_TIMEOUT_S = 30.0
#: OpenCode's built-in agents: whether each is a primary agent a prompt with no agent
#: can run on (OpenCode 1.18.34).
BUILTIN_AGENTS = {"build": "primary", "plan": "primary", "general": "subagent",
                  "explore": "subagent", "compaction": "hidden", "title": "hidden",
                  "summary": "hidden"}
#: What a refusal a retry cannot fix means, by status (comms' wording).
MEANINGS = {400: "a request the server refuses", 401: "the server password did not match",
            403: "forbidden", 404: "this launch's session is gone"}


class OpenCodeOffline(OSError):
    """The server, or the session, could not be reached."""


class OpenCodeRefused(OpenCodeOffline):
    """The host doesn't run this OpenCode: the reason says what is wrong and the way on.
    No retry mends it."""


def unknown_major_words(version: str) -> str:
    """The refusal of a major version turns doesn't run."""
    return (f"turns can't run OpenCode {version}; it runs 1.x and 2.x. Install a 2.x: "
            f"{INSTALL_2X}")


def unreadable_words(binary: str, text: str | None, said: str | None = None) -> str:
    """The refusal of a binary whose version can't be read; `said`, when given, is what
    the command did (`VersionRead.said`)."""
    return f"{_unread_words(binary, text, said)}. Install a 2.x: {INSTALL_2X}"


def _unread_words(binary: str, text: str | None, said: str | None) -> str:
    if said is None:
        said = f"it printed {text!r}" if text else "it printed nothing"
    return f"{binary} didn't say its version; {said}"


def pick_wire(binary: str, text: str | None, said: str | None = None):
    """The wire for the version line `text` of `binary`; raises `OpenCodeRefused` for a
    version that can't be read, saying what the command did (`said`), and for a major
    turns doesn't run."""
    from .opencode_wire import wire_for

    number = version_number(text)
    if number is None:
        raise OpenCodeRefused(unreadable_words(binary, text, said))
    wire = wire_for(major_version(number))
    if wire is None:
        raise OpenCodeRefused(unknown_major_words(number))
    return wire


def backoff_delays(rng=random):
    delay = RECONNECT_WAIT
    while True:
        yield min(delay, BACKOFF_MAX) * (1 + rng.uniform(-BACKOFF_JITTER, BACKOFF_JITTER))
        delay = min(delay * BACKOFF_FACTOR, BACKOFF_MAX)


def _overlay_config(base: Mapping, additions: Mapping) -> dict:
    """Lay `additions` over a config object, recursively where both sides are tables.

    OpenCode merges its config files this way. Keeping that shape here lets a host add
    instructions, MCP servers and permission rows without dropping unrelated settings in
    an exported ``OPENCODE_CONFIG_CONTENT`` object.
    """
    config = dict(base)
    for key, value in additions.items():
        before = config.get(key)
        config[key] = _overlay_config(before, value) \
            if isinstance(before, Mapping) and isinstance(value, Mapping) else value
    return config


def config_content(env: Mapping[str, str], *, variable: str = "OPENCODE_CONFIG_CONTENT"
                   ) -> dict:
    """The JSON object `variable` exports, or an empty object when it is absent or
    empty, as OpenCode reads it.

    The error deliberately names only the variable, never its value.
    """
    text = env.get(variable)
    if not text:
        return {}
    try:
        value = json.loads(text)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{variable} must be a JSON object") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{variable} must be a JSON object")
    return value


def launch_config(options: Mapping, instructions_path: Path | None,
                  instruction_files: Sequence[str] = (), *, base: Mapping | None = None
                  ) -> dict:
    """What `OPENCODE_CONFIG_CONTENT` carries: the caller's config underneath `options`,
    with turns' `instructions` file first when there is one, followed by the caller's
    instruction files."""
    config = _overlay_config(base or {}, options)
    instructions = [str(instructions_path)] if instructions_path is not None else []
    instructions += [str(path) for path in instruction_files]
    if instructions:
        config["instructions"] = instructions
    return config


def outcome_of(last: dict, *, errored: bool) -> str:
    """A turn's outcome from its last assistant message and whether the session reported
    an error during it."""
    error = last.get("error")
    if isinstance(error, dict) and error.get("name") == ABORTED:
        return "aborted"
    if errored or error or not last or last.get("finish") == "error":
        return "error"
    if last.get("finish") == "content-filter":
        return "refusal"
    return "answer"


def model_of(info: dict) -> tuple[str, str] | None:
    """`(providerID, modelID)` of a message's info, read flat or under `model`, or
    None."""
    for source in (info, info.get("model")):
        if isinstance(source, dict):
            provider, model = source.get("providerID"), source.get("modelID")
            if isinstance(provider, str) and provider and isinstance(model, str) and model:
                return provider, model
    return None


def model_option(options: Mapping) -> tuple[str, str] | None:
    """`(providerID, modelID)` from a `model` option written `provider/model`, or None."""
    value = options.get("model")
    if not isinstance(value, str):
        return None
    provider, _, model = value.partition("/")
    return (provider, model) if provider and model else None


def default_agent_model(config) -> dict | None:
    """`{"agent": name, "model": "provider/model" or None}` for the agent OpenCode runs
    a prompt that names none on, from the merged config `opencode debug config`
    prints, or None when it cannot be named from that config.

    `default_agent` when the config sets it; else `build`, unless the config disables,
    hides, renames or demotes it. In any other case OpenCode takes the first visible
    primary agent of a list the config does not print, so this answers None."""
    if not isinstance(config, dict):
        return None
    agents = config.get("agent") if isinstance(config.get("agent"), dict) else {}
    modes = config.get("mode") if isinstance(config.get("mode"), dict) else {}

    def entry(name):
        a, m = agents.get(name, {}), modes.get(name)
        if not isinstance(a, dict) or (m is not None and not isinstance(m, dict)):
            return None
        merged = dict(a)
        if m is not None:
            merged.update(m)
            merged["mode"] = "primary"
        return merged

    def usable(name, merged) -> bool:
        if merged is None:
            return False
        if merged.get("disable") is True or merged.get("hidden") is True:
            return False
        if merged.get("name") not in (None, name):
            return False
        mode = merged.get("mode")
        if mode is None:
            if name not in agents and name not in modes:
                return BUILTIN_AGENTS.get(name) == "primary"
            mode = {"primary": "primary"}.get(BUILTIN_AGENTS.get(name), "all")
        return mode in ("primary", "all")

    default = config.get("default_agent")
    name = default if default is not None else "build"
    if not isinstance(name, str) or not name:
        return None
    merged = entry(name)
    if not usable(name, merged):
        return None
    model = merged.get("model")
    if model is not None and (not isinstance(model, str) or "/" not in model):
        return None
    return {"agent": name, "model": model}


#: What `run_opencode` gives as the exit code of a command that didn't end.
COULD_NOT_RUN, TIMED_OUT = -1001, -1002


def run_opencode(binary: str, args: Sequence[str], *, env: Mapping, cwd: str,
                 timeout_s: float = READ_TIMEOUT_S, waiting: str | None = None,
                 include_stderr: bool = False,
                 ) -> tuple[int, str]:
    """`binary args` with `env` in `cwd`, within `timeout_s`: its exit code and stdout (after
    its stderr with `include_stderr`), `(COULD_NOT_RUN, "")`, or `(TIMED_OUT, "")` once the
    time is up and everything the command started has been ended. `waiting` is printed once
    the command has taken five seconds."""
    from moxi import proc

    timer = threading.Timer(5, lambda: print(waiting, file=sys.stderr, flush=True)) \
        if waiting is not None and timeout_s > 5 else None
    if timer is not None:
        timer.start()
    try:
        done = proc.run([binary, *args], timeout_s=timeout_s, env=dict(env), cwd=cwd,
                        end_tree=True)
    except subprocess.TimeoutExpired:
        return TIMED_OUT, ""
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("opencode %s could not be run: %s", " ".join(args), exc)
        return COULD_NOT_RUN, ""
    finally:
        if timer is not None:
            timer.cancel()

    def text(value) -> str:
        return value.decode("utf-8", errors="replace") \
            if isinstance(value, bytes) else (value or "")

    stdout = text(done.stdout)
    output = f"{text(done.stderr)}\n{stdout}" if include_stderr else stdout
    return done.returncode, output


def resolve_binary(path: str | None = None) -> str | None:
    """`opencode` on PATH, else the installer's directory, as an absolute path."""
    found = shutil.which(BINARY, path=path)
    if found:
        return str(Path(found).absolute())
    installed = INSTALL_DIR.expanduser() / BINARY
    if installed.is_file() and os.access(installed, os.X_OK):
        return str(installed)
    return None


#: How many lines of what `--version` printed a refusal shows, and how long each may be.
SAID_LINES, SAID_WIDTH = 5, 200


class VersionRead(NamedTuple):
    """What `binary --version` gave: the version line (`version_text`'s), and in words
    what the command did, for a refusal: its exit code and the last lines it printed,
    stdout and stderr, or that it timed out or couldn't be started."""

    text: str | None
    said: str


def version_read(binary: str) -> VersionRead:
    """Run `binary --version` once: the first stdout line, stripped, when it exits 0
    and prints one, and what it did."""
    from moxi import proc

    try:
        done = proc.run([binary, "--version"], timeout_s=VERSION_TIMEOUT_S,
                        env=dict(os.environ), cwd=os.getcwd(), end_tree=True)
    except subprocess.TimeoutExpired:
        return VersionRead(None, f"it did not end within {VERSION_TIMEOUT_S:g} s")
    except (OSError, subprocess.SubprocessError) as exc:
        return VersionRead(None, f"it could not be started ({exc})")

    def text(value) -> str:
        return value.decode("utf-8", errors="replace") \
            if isinstance(value, bytes) else (value or "")

    out, err = text(done.stdout), text(done.stderr)
    lines = out.strip().splitlines()
    first = lines[0].strip() if done.returncode == 0 and lines else None
    if done.returncode == 0:
        return VersionRead(first, f"it printed {first!r}" if lines else "it printed nothing")
    printed = [line.rstrip()[:SAID_WIDTH] for line in f"{out}\n{err}".splitlines()
               if line.strip()][-SAID_LINES:]
    shown = ("printed:\n" + "\n".join(f"  {line}" for line in printed)) if printed \
        else "printed nothing"
    return VersionRead(None, f"it exited {done.returncode} and {shown}")


def version_text(binary: str) -> str | None:
    """The first line `binary --version` prints, stripped: `1.18.34` on OpenCode 1,
    `opencode v2.4.3` on OpenCode 2. None when it can't be run, exits non-zero or
    prints nothing."""
    return version_read(binary).text


def major_version(text: str | None) -> int | None:
    """The major version in `version_text`'s line (its first `N.N.N`), or None."""
    found = version_number(text)
    return int(found.split(".", 1)[0]) if found else None


def version_number(text: str | None) -> str | None:
    """The first `N.N.N` in `version_text`'s line, or None."""
    found = re.search(r"\d+\.\d+\.\d+", text or "")
    return found.group(0) if found else None


@dataclass
class _Post:
    """The delivery in flight: posted, or about to be, under `mid`. On OpenCode 2 a held
    post is one too, with no delivery."""

    delivery: Delivery | None
    mid: str
    text: str = ""              # what was posted, sent again under the same id
    admitted: bool = False      # its user message was seen
    uncertain: bool = False     # the post or its delete is unsettled; the reconcile decides
    restarted: bool = False     # out when its server was lost (OpenCode 2)
    # OpenCode 2: where it went, and what became of its posts.
    sid: str | None = None      # the session it was posted to
    at: float = 0.0             # when it was first posted, in ms: older messages aren't it
    tries: int = 0              # posts again without a 2xx
    spent: bool = False         # posted again once with a 2xx
    ending: bool = False        # out of the inbox for good: it ends once that is shown
    sending: bool = False       # a post of it is on its way
    answer: str = ""            # the server's last answer to a post that failed


@dataclass
class _GivenUp:
    """An item of the host's in an OpenCode 2 inbox that the host gave up and has not
    yet seen out of it; `delivery_id` is told once its end is shown."""

    sid: str
    mid: str
    delivery_id: str | None = None
    post: _Post | None = None
    at: float = 0.0
    deleted: bool = False
    fails: int = 0


@dataclass
class _Text:
    """Text at a clear or a compaction that waits in an OpenCode 2 inbox as one
    synthetic item of the host's, for the person's next prompt."""

    sid: str
    mid: str
    text: str


def _joined(*parts: str | None) -> str | None:
    """The parts that aren't empty, separated by a blank line; None for none."""
    found = [part for part in parts if part]
    return "\n\n".join(found) if found else None


class _SessionGone(Exception):
    """The first page of a session's messages answered 404."""


class OpenCodeHarness(Harness):
    name = "opencode"
    can = Wire1.can
    mod_version = None

    def __init__(self, cwd, *, instructions: str | None = None,
                 instruction_files: Sequence[str] = (), env=None, options=None,
                 binary: str | None = None, server_factory=None, backoff_factory=None,
                 silence: float | None = None, resume: str | None = None,
                 fork: str | None = None, asks: str | None = None,
                 watched: bool = False, reader=None, version=None,
                 guards_wait: float = GUARDS_WAIT):
        if resume is not None and fork is not None:
            raise ValueError("a launch resumes a session or forks one, not both")
        for flag, value in (("resume", resume), ("fork", fork)):
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValueError(f"{flag} names a session id")
        if asks is not None and asks not in ASK_ANSWERS:
            raise ValueError(f"asks is one of {', '.join(ASK_ANSWERS)}, or None")
        if options is not None and not isinstance(options, Mapping):
            raise TypeError("options must be a mapping")
        options = dict(options or {})
        owned = OWNED_OPTIONS.intersection(options)
        if owned:
            raise ValueError(f"OpenCode options name keys turns owns: "
                             f"{', '.join(sorted(owned))}")
        try:
            json.dumps(options)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"OpenCode options are not a JSON object: {exc}") from exc
        caller_env = {str(k): str(v) for k, v in (env or {}).items()}
        owned_env = OWNED_ENV.intersection(caller_env)
        if owned_env:
            raise ValueError(f"env names variables the OpenCode host sets: "
                             f"{', '.join(sorted(owned_env))}")
        self.cwd = str(Path(cwd).resolve())
        self.instructions = instructions
        self.instruction_files = tuple(str(path) for path in instruction_files)
        self.options = options
        self.env = {k: v for k, v in os.environ.items() if k not in OWNED_ENV}
        self.env.update(caller_env)
        self.binary = binary
        #: What this host says to OpenCode's server (`opencode_wire`).
        self.wire = Wire1()
        self.password = secrets.token_urlsafe(24)
        self.instructions_path: Path | None = None
        self.pid = os.getpid()
        self.resume = resume
        self.fork = fork
        #: How the host answers its session's asks; None leaves them to a client.
        self.asks = asks
        #: The window (`opencode_host.OpenCodeWindow`) once one is open, else None.
        self.window = None
        self._server_factory = server_factory or Server
        self._backoff_factory = backoff_factory or backoff_delays
        self._silence = silence
        #: Runs `opencode` for the report's reads, `run_opencode`'s form.
        self._reader = reader or run_opencode
        #: Reads the binary's version before each server start: a `VersionRead`, or
        #: the line alone in `version_text`'s form.
        self._version = version or version_read
        #: The OpenCode version the server runs, as the last start read it.
        self.version: str | None = None
        #: The kind of store the session is kept in, named for a reader of its cache:
        #: "opencode-2" on OpenCode 2, None on 1.
        self.cache_store: str | None = None
        #: The features the server's description lacks a route for, turned off.
        self.off: frozenset = frozenset()
        #: OpenCode's database path, as the last server start's read found it; None
        #: when that read failed.
        self.cache_source: str | None = None
        #: The default agent and its model (`default_agent_model`), as the last server
        #: start's read found it; None when that read failed or named no agent.
        self.agent_model: dict | None = None

        self.server: Server | None = None
        self.http: Http | None = None
        self.stream: EventStream | None = None
        self.session_id: str | None = None
        self.trouble: str | None = None

        self._lock = threading.RLock()
        self._changed = threading.Condition(self._lock)
        self._stop = threading.Event()
        self._supervisor: threading.Thread | None = None
        self._delays = None
        self._ready = False             # stream open and reconciled
        self._reconcile_wanted = False
        self._busy = False              # the session's own status says it runs
        self._turn_id: str | None = None   # the turn the ledger holds open
        self._held = False              # its tie is not decided yet
        self._errored = False           # `session.error` during the open turn
        self._last: dict = {}           # the open turn's latest assistant message
        self._last_user: str | None = None  # the latest user message not yet a turn's
        self._seen_users: set[str] = set()  # OpenCode sends a user message again in its turn
        self._turns = 0
        self._post: _Post | None = None
        self._children: set[str] = set()     # child sessions the stream announced
        #: The folder the hosted session lives in, as its record names it.
        self.session_dir: str | None = None
        #: Shells that ran when the host moved to another session: the old one's.
        self._old_shells: set[str] = set()
        self._foreign: set[str] = set()      # sessions whose hooks were logged as not ours
        #: The listeners' context at `Ready(startup)`, until the first delivery takes it.
        self._start_context: str | None = None
        #: True once `Ready(startup)`'s listeners returned and their context was stored.
        self._ready_listeners_done = False
        #: Whether someone attends the session (a window); a guard's judge that doesn't
        #: answer then asks no one.
        self.watched = watched
        self.guards = None
        self.hook_server = None
        #: The hook server's `moxi.ipc` name once it serves, which the server's
        #: environment names; None before, or when it can't be served.
        self.hooks: str | None = None
        self._asks_done: dict[str, None] = {}   # asks answered or being answered
        #: Set once the session is loaded and its stream reconciled, just before
        #: `Ready(startup)` is raised.
        self.started = threading.Event()
        #: The session's context, in tokens, from its last assistant message that gave
        #: one; None before the first.
        self._context: int | None = None
        #: Whether the open turn was already held once by a stop answer.
        self._stop_held = False
        #: The message id of a held post whose loop has not resumed yet, None when
        #: no held post waits: a second idle notice for the same idle is not a new
        #: idle. `_settle_hold_locked` clears it.
        self._hold_mid: str | None = None
        #: That held post had no answer, so its absence from the session's
        #: messages means the server never took it.
        self._hold_uncertain = False
        #: One thread asks at one idle; the others that meet it ask nothing.
        self._stop_asking = False
        #: Message ids of held posts, which belong to the turn they hold.
        self._held_mids: set[str] = set()
        #: Message ids of the start text the host posted with no reply: no turn's.
        self._own_mids: set[str] = set()
        #: While the host's own clear creates a session: the top-level sessions created
        #: meanwhile, noted instead of followed. None when no create is in flight.
        self._created_noted: list[str] | None = None
        #: Sessions the host's own clear created, which the window-follow path skips.
        self._own_sessions: set[str] = set()
        # OpenCode 2 (`Wire2`): the inbox and the turn's edges.
        self._guards_wait = guards_wait
        #: Inbox items by id, as `session.inbox.enqueued` typed them.
        self._items: dict[str, str] = {}
        #: Whether a step has run in the open turn, and its last finish.
        self._stepped = False
        self._finish: str | None = None
        #: OpenCode's words for the last failed execution or step.
        self._last_error: str | None = None
        #: The held post on OpenCode 2, kept as a post is, while `_hold_mid` names it.
        self._hold_post: _Post | None = None
        #: Items whose cancellation may be the host's own. The stream clears the mark
        #: on cancellation or enqueue. An inbox read can also show a failed delete
        #: left the item waiting.
        self._cancelling: set[str] = set()
        #: Items the host gave up and has not yet seen out of their session's inbox.
        self._given_up: list[_GivenUp] = []
        #: How often the stream has spoken of the hosted session; a reconcile applies
        #: what can age only when this is unchanged over its reads.
        self._said = 0
        #: The event stream in use, by number: an event of a replaced one is dropped.
        self._stream_no = 0
        #: One sweep at a time.
        self._sweeping = threading.RLock()
        #: Text at a clear or a compaction on OpenCode 2 that isn't in the inbox yet:
        #: placed there once the session is idle, or taken by the next delivery.
        self._text_due: str | None = None
        #: That text once it waits in the inbox (`_Text`), until it is delivered, taken
        #: out, or taken by a delivery of the host's. The sweep keeps it only while
        #: this names it.
        self._text: _Text | None = None
        #: One placing or taking of that text at a time.
        self._texting = threading.Lock()
        #: The compaction this host asked for on OpenCode 2, `(request id, session)`,
        #: until its end or its failure is read; None when none is asked.
        self._compacting: tuple[str, str] | None = None

    # -- life ----------------------------------------------------------------------------

    def attach(self, endpoint) -> None:
        super().attach(endpoint)
        if self.instructions:
            self.instructions_path = endpoint.dir / INSTRUCTIONS_FILE
        from . import codex_hooks
        from .guards.run import GuardRunner

        self.guards = GuardRunner(self.name, env=endpoint.env, settings=self._guard_settings,
                                  watched=self.watched)
        self.hook_server = codex_hooks.IpcHookServer(
            self, codex_hooks.hooks_name(endpoint.name), render=codex_hooks.render_opencode)

    def _guard_settings(self) -> tuple[list[str], int]:
        from . import config as turns_config
        from .guards import MAX_WAIT_KEY, ON_KEY

        settings = turns_config.load(self.endpoint.env)
        return list(settings[ON_KEY]), min(int(settings[MAX_WAIT_KEY]), JUDGE_CAP_MS)

    @property
    def is_ready(self) -> bool:
        """Whether the server is up, the session loaded and the stream reconciled."""
        with self._lock:
            return self._ready and self.http is not None and bool(self.session_id)

    def server_env(self) -> dict:
        env = dict(self.env)
        if self.wire.major == 2:
            # OpenCode 2 prefers it to the server password: turns owns it there.
            env.pop("OPENCODE_PASSWORD", None)
        env["OPENCODE_SERVER_PASSWORD"] = self.password
        if self.hooks is not None:
            from .opencode_plugin import HOST_ENV

            env[HOST_ENV] = self.hooks
        env["OPENCODE_CONFIG_CONTENT"] = json.dumps(
            launch_config(self.options, self.instructions_path, self.instruction_files))
        return env

    def start(self) -> None:
        """Server up, the session created, the stream open and reconciled, `Ready`. Any
        failure here raises with its reason, and the launch fails."""
        if self.instructions_path is not None:
            fd = os.open(self.instructions_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
                         0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(str(self.instructions))
        self._serve_hooks()
        self._bring_up()
        self._load_session()
        self._connect_stream()
        # Up from here: a caller may hold the session once `Ready` is raised, and the
        # listeners it asks may take a while.
        self.started.set()
        self._ready_event("startup", self.session_id)
        with self._lock:
            self._ready_listeners_done = True
            self._changed.notify_all()
        self._supervisor = threading.Thread(target=self._supervise, daemon=True,
                                            name="turns-opencode-supervisor")
        self._supervisor.start()

    def _serve_hooks(self) -> None:
        """Load the guard table and serve the hook server the plugin pings. One that
        can't be served leaves the plugin guards-only, logged."""
        if self.guards is not None:
            self.guards.reload()
            self.guards.record_facts()
        if self.hook_server is None:
            return
        try:
            self.hook_server.start()
        except OSError as exc:
            log.warning("the OpenCode host's hook server can't be served (%s): the "
                        "plugin judges this session's calls guards-only", exc)
            return
        self.hooks = self.hook_server.name

    def _bring_up(self) -> None:
        binary = self.binary or resolve_binary(self.env.get("PATH"))
        if binary is None:
            raise OpenCodeOffline("no opencode binary resolves (`opencode` on PATH, or "
                                  f"{INSTALL_DIR}/opencode)")
        if self.server is not None:
            # The next server starts once the last one and what it started are gone,
            # also while its version waits to be read again.
            self.server.stop(wait=True)
        self._pick_wire(binary)
        from .opencode_plugin import points as plugin_points

        points = plugin_points()
        log.info("OpenCode tool points at server start: pre %s, after %s%s",
                 points["pre"], points["after"],
                 f" ({points['reason']})" if points.get("reason") else "")
        # OpenCode 1's argv is the server's own default.
        argv = {} if self.wire.major == 1 else {"argv": self.wire.serve_argv(binary)}
        server = self._server_factory(binary, env=self.server_env(), cwd=self.cwd,
                                      on_line=_log_line, **argv)
        try:
            self.server = server.start()
        except OSError as exc:
            # Never untied: the first start fails, a restart tries again.
            raise OpenCodeOffline(f"the OpenCode {self.version} server could not be "
                                  f"started tied to the host: {exc}") from exc
        url = server.wait_listening()
        if not url:
            last = list(getattr(server, "last_lines", ()) or ())
            said = ("; its last lines:\n" + "\n".join(last)) if last else ""
            raise OpenCodeOffline(f"the OpenCode {self.version} server never said where "
                                  f"it listens (exit {server.returncode}){said}")
        self.http = Http(url, self.password)
        if self.wire.major == 2:
            try:
                self._check_server()
            except OpenCodeRefused:
                raise
            except OpenCodeOffline:
                # A restart's description that couldn't be read: this server goes, and
                # the next round starts one again and reads it.
                server.stop(wait=True)
                raise
            self._wait_guards()
        if self.wire.major == 1:
            self._read_report(binary)
        else:
            # OpenCode 2's `db path` is gone and its `debug config` starts a background
            # service that stays: it is asked `debug paths`, and its own server.
            self._read_report_2(binary)

    def _check_server(self) -> None:
        """Read an OpenCode 2 server's `/openapi.json` once: refuse it when it lacks what
        a start, a session, a delivery or a turn needs, or can't be read, and turn off
        each feature whose route is missing, logged."""
        from .opencode_wire import check_openapi

        tried = " ".join([*_OPENCODE_INSTALL_2[:-1], f"@opencode/cli@{NEWEST_TRIED}"])
        way_on = f"The newest version turns was tried on is {NEWEST_TRIED}: {tried}"
        # At a restart only a description that was read and lacks a piece ends the
        # session; one that can't be read is read again after the supervisor's delay.
        unread = OpenCodeOffline if self.started.is_set() else OpenCodeRefused
        try:
            status, doc = self.http.json("GET", self.wire.description)
        except (Unreachable, NoAnswer) as exc:
            raise unread(f"OpenCode {self.version}'s /openapi.json could not be "
                         f"read ({exc}). {way_on}") from exc
        if status != 200 or not isinstance(doc, dict):
            raise unread(f"OpenCode {self.version}'s /openapi.json could not be "
                         f"read (it answered {status}). {way_on}")
        missing, off = check_openapi(doc)
        if missing:
            raise OpenCodeRefused(f"OpenCode {self.version} no longer has "
                                  f"{', '.join(missing)}, which turns needs. {way_on}")
        with self._lock:
            self.off = frozenset(off)
            if "compact" in self.off:
                self.can = self.can - {"compact"}
        if off:
            log.warning("OpenCode %s has no route for %s: turned off", self.version,
                        ", ".join(off))
        if self.fork is not None and "fork" in self.off:
            raise OpenCodeOffline(f"forking session {self.fork}: OpenCode {self.version} "
                                  "has no fork route")

    def _pick_wire(self, binary: str) -> None:
        """Read the binary's version and pick the wire by its major. Raises
        `OpenCodeRefused` for a version the host doesn't run, and for a major that
        changed since the session's first server start."""
        read = self._version(binary)
        text, said = (read.text, read.said) if isinstance(read, VersionRead) \
            else (read, None)
        number = version_number(text)
        if number is None and self.started.is_set():
            # A restart ends the session only on a version that was read: this one is
            # read again after the supervisor's delay, and no server starts before.
            raise OpenCodeOffline("waiting to read the OpenCode version again: "
                                  + _unread_words(binary, text, said))
        wire = pick_wire(binary, text, said)
        if self.server is not None and wire.major != self.wire.major:
            raise OpenCodeRefused(
                f"{binary} is OpenCode {number} now, a major version other than the "
                f"{self.version} this session started on; start the session again")
        log.info("OpenCode %s at %s: wire %d", number, binary, wire.major)
        with self._lock:
            self.version = number
            if self.server is None:
                self.wire = wire
                self.can = wire.can
                self.cache_store = "opencode-2" if wire.major == 2 else None

    def _read_report(self, binary: str) -> None:
        """Ask OpenCode, under the server's environment, for the database path and the
        merged config; keep what each read gave, None for a read that failed."""
        env = self.server_env()
        code, out = self._reader(binary, ["db", "path"], env=env, cwd=self.cwd)
        lines = out.strip().splitlines() if code == 0 else []
        source = lines[-1].strip() if lines else None
        code, out = self._reader(binary, ["debug", "config"], env=env, cwd=self.cwd)
        named = None
        if code == 0:
            try:
                named = default_agent_model(json.loads(out))
            except ValueError:
                named = None
        with self._lock:
            self.cache_source = source or None
            self.agent_model = named
        if source is None or named is None:
            log.info("the OpenCode report read %s", ", ".join(
                f"no {what}" for what, got in (("cache source", source),
                                                ("agent model", named)) if got is None))

    def _read_report_2(self, binary: str) -> None:
        """OpenCode 2's report: the database from the `db` line of `opencode debug paths`,
        run under the server's environment, and the default agent's model from the
        server's own agents and config. A read that fails leaves its fact None, with one
        line in the log, and never stops the start."""
        code, out = self._reader(binary, list(self.wire.paths_args),
                                 env=self.server_env(), cwd=self.cwd)
        source = database_of(out) if code == 0 else None
        named = None
        try:
            status, agents = self.http.json("GET", self.wire.agents)
            if status == 200:
                found, documents = self.http.json("GET", self.wire.config)
                if found == 200:
                    named = agent_model_2(self.wire.data(agents), documents)
        except (Unreachable, NoAnswer) as exc:
            log.info("the OpenCode server's agents could not be read: %s", exc)
        with self._lock:
            self.cache_source = source
            self.agent_model = named
        if source is None or named is None:
            log.info("the OpenCode %s report read %s", self.version, ", ".join(
                f"no {what}" for what, got in (("cache source", source),
                                                ("agent model", named)) if got is None))

    def _load_session(self) -> None:
        """The session this launch hosts: a new one, the one `resume` names, or a fork of
        the one `fork` names."""
        doing, method, path, request = self.wire.session_request(resume=self.resume,
                                                                 fork=self.fork)
        status, body = self._first_answer(doing, method, path, request)
        if status == 404 and (self.resume is not None or self.fork is not None):
            more = f". {UNKNOWN_ON_2}" if self.wire.major == 2 else ""
            raise OpenCodeOffline(f"{doing}: the server has no such session in "
                                  f"{self.cwd}{more}")
        body = self.wire.session_of(body) if status == 200 else None
        if body is None or not body.get("id"):
            raise OpenCodeOffline(f"{doing} answered {status}")
        if self.resume is not None and body["id"] != self.resume:
            raise OpenCodeOffline(f"{doing} answered session {body['id']}")
        with self._lock:
            self.session_id = body["id"]
            self.session_dir = _work_dir_of(body)
        if self.resume is not None:
            log.info("resumed OpenCode session %s", self.session_id)
        elif self.fork is not None:
            log.info("forked OpenCode session %s into %s", self.fork, self.session_id)
        else:
            log.info("started OpenCode session %s", self.session_id)

    def _first_answer(self, doing: str, method: str, path: str, body) -> tuple:
        """The session's request, the first the server takes: OpenCode may install its
        plugins' packages before it answers it. It is waited for while the server runs,
        up to `FIRST_START_WAIT_S`, and once it has taken `FIRST_START_SAY_S` the host
        says in its terminal what it waits for. Raises `OpenCodeOffline`."""
        from . import opencode_server as server_mod

        wait_s, say_s = server_mod.FIRST_START_WAIT_S, server_mod.FIRST_START_SAY_S
        got: list = []

        def ask() -> None:
            try:
                got.append(self.http.json(method, path, body, timeout=wait_s))
            except (Unreachable, NoAnswer) as exc:
                got.append(exc)

        asking = threading.Thread(target=ask, daemon=True, name="turns-opencode-first")
        asking.start()
        began = time.monotonic()
        said = False
        while not got:
            asking.join(0.1)
            if got:
                break
            if self._stop.is_set():
                raise OpenCodeOffline(f"{doing}: the launch was stopped")
            server = self.server
            if server is not None and not server.alive:
                raise OpenCodeOffline(f"{doing}: the opencode server ended before it "
                                      f"answered (exit {server.returncode})")
            waited = time.monotonic() - began
            if waited >= wait_s:
                raise OpenCodeOffline(f"{doing}: OpenCode didn't answer within "
                                      f"{wait_s:g} s")
            if not said and waited >= say_s:
                print(f"Waiting for OpenCode to make its first session: on a first start "
                      f"it installs its plugins' packages first, which can take minutes "
                      f"on a slow network. Moxi waits while its server runs, up to "
                      f"{wait_s / 60:g} minutes.", file=sys.stderr, flush=True)
                said = True
        if isinstance(got[0], Exception):
            raise OpenCodeOffline(f"{doing}: {got[0]}") from got[0]
        return got[0]

    def _connect_stream(self) -> None:
        with self._lock:
            self._ready = False
        old, self.stream = self.stream, None
        if old is not None:
            old.close("replaced")
        silence = self.wire.silence if self._silence is None else self._silence
        with self._lock:
            self._stream_no += 1
            number = self._stream_no
        stream = EventStream(self.http, on_event=lambda event: self._from_stream(
                                 number, event),
                             on_close=self._on_stream_close, silence=silence,
                             path=self.wire.events)
        try:
            stream.start()
        except (Unreachable, NoAnswer) as exc:
            raise OpenCodeOffline(f"the event stream did not open: {exc}") from exc
        self.stream = stream
        self.reconcile()

    def _from_stream(self, number: int, event: dict) -> None:
        """An event of the stream `number`: dropped once another stream replaced it."""
        with self._lock:
            if number != self._stream_no:
                return
        self.on_event(event)

    def _on_stream_close(self, reason: str) -> None:
        with self._lock:
            self._ready = False
            self._changed.notify_all()
        if not self._stop.is_set():
            log.warning("the OpenCode event stream closed: %s", reason)

    def close(self) -> None:
        if self._stop.is_set():
            return
        self._stop.set()
        window, self.window = self.window, None
        if window is not None:
            window.stop()
        if self.wire.major == 2 and self.http is not None and self.server is not None:
            # The host stopping gives up what it put in the inbox.
            with self._lock:
                self._post = None
                self._hold_mid, self._hold_post = None, None
                self._text = None
            failed: list = []

            def sweep() -> None:
                try:
                    self._sweep(timeout=CLOSE_WAIT)
                except (OpenCodeOffline, Unreachable, NoAnswer) as exc:
                    failed.append(exc)

            # At most its 2 s, a sweep under way included: what is left the next start
            # deletes.
            sweeping = threading.Thread(target=sweep, daemon=True,
                                        name="turns-opencode-close-sweep")
            sweeping.start()
            sweeping.join(CLOSE_WAIT)
            if sweeping.is_alive():
                failed.append(f"it took more than {CLOSE_WAIT:g} s")
            for exc in failed[:1]:
                log.warning("the host stops and could not read the inbox (%s): its own "
                            "mail there may still run; the session's next start "
                            "deletes it", exc)
            with self._lock:
                left = [g.mid for g in self._given_up if not g.deleted]
            if left and not failed:
                log.warning("the host stops and could not take %s out of the inbox: "
                            "that mail may still run; the session's next start deletes "
                            "it", ", ".join(left))
        with self._lock:
            self._ready = False
            self._changed.notify_all()
        if self.stream is not None:
            self.stream.close()
        if self.server is not None:
            self.server.stop()
        if self.hook_server is not None:
            self.hook_server.stop()
        if self.guards is not None:
            self.guards.close()
        if self.instructions_path is not None:
            with contextlib.suppress(OSError):
                self.instructions_path.unlink()
        with contextlib.suppress(OSError, AttributeError):
            self.endpoint.dir.rmdir()
        if (self._supervisor is not None
                and self._supervisor is not threading.current_thread()):
            self._supervisor.join(timeout=2.0)

    # -- supervision ---------------------------------------------------------------------

    def _supervise(self) -> None:
        while not self._stop.wait(SUPERVISE_POLL):
            try:
                if self.server is not None and not self.server.alive:
                    self._server_lost()
                    self._bring_up()
                    self._connect_stream()
                elif self.stream is None or self.stream.closed.is_set():
                    self._connect_stream()
                elif self._reconcile_wanted:
                    self.reconcile()
                self._delays = None
                self.trouble = None
            except OpenCodeRefused as exc:
                if self._stop.is_set():
                    return
                self.trouble = str(exc)
                log.error("%s", exc)
                self.endpoint.on_gone(str(exc))
                return
            except (OpenCodeOffline, Unreachable, NoAnswer) as exc:
                if self._stop.is_set():
                    return
                self.trouble = str(exc)
                log.warning("the OpenCode server is not reachable: %s", exc)
                if self._delays is None:
                    self._delays = self._backoff_factory()
                self._stop.wait(next(self._delays))
            except Exception:                                   # noqa: BLE001
                log.exception("the OpenCode supervisor failed a round")
                self._stop.wait(SUPERVISE_POLL)

    def _server_lost(self) -> None:
        """The server exited: its open turn ends `error` and its pending compaction
        fails. A posted delivery the stream saw admitted reads `Lost`; the reconcile
        against the new server decides the rest."""
        code = self.server.returncode if self.server is not None else None
        log.warning("the opencode server exited (%s); starting it again", code)
        with self._lock:
            self._ready = False
            self._busy = False
            self._cancelling.clear()
            self._end_turn_locked("error")
            if self._compacting is not None:
                request_id, _ = self._compacting
                self._compacting = None
                self.endpoint.command_settled(
                    request_id, Failed("the OpenCode server exited during compaction"))
            post = self._post
            if post is not None and not post.admitted:
                # Not seen on the stream: the reconcile reads the new server's messages
                # and posts it again if it never went in.
                post.uncertain = True
                post.restarted = True
            elif post is not None:
                self._post = None
                self.endpoint.lost(post.delivery.id,
                                   f"untied: the opencode server exited ({code})")
            self._changed.notify_all()

    # -- reconcile -----------------------------------------------------------------------

    def reconcile(self) -> None:
        """After the stream (re)opens, or a post had no answer: read the session's status
        and its messages, settle what the stream missed, then let posts go in. One that
        fails, at any step, stays wanted."""
        try:
            if self.wire.major == 2:
                self._reconcile_2()
            else:
                self._reconcile_1()
        except BaseException:
            with self._lock:
                self._reconcile_wanted = True
            raise

    def _reconcile_1(self) -> None:
        sid = self.session_id
        with self._lock:
            # The held post waiting before the reads: one posted after them is
            # not settled by what they say.
            hold_mid, hold_uncertain = self._hold_mid, self._hold_uncertain
        try:
            status, body = self.http.json("GET", self.wire.status)
            mstatus, messages = self.http.json("GET", self.wire.messages(sid))
        except (Unreachable, NoAnswer) as exc:
            raise OpenCodeOffline(f"reconciling: {exc}") from exc
        if status != 200 or not isinstance(body, dict):
            raise OpenCodeOffline(f"the session status read answered {status}")
        if mstatus == 404:
            self._fatal(404, "this launch's session is no longer on the server")
            return
        if mstatus != 200 or not isinstance(messages, list):
            raise OpenCodeOffline(f"reading the session's messages answered {mstatus}")
        idle = self.wire.idle(status, body, sid)
        infos = [((m or {}).get("info") or {}) for m in messages]
        by_id = {i.get("id"): i for i in infos}
        last = next((i for i in reversed(infos) if i.get("role") == "assistant"), {})
        retry = None
        held = False
        hold_failed = False
        if hold_mid is not None:
            if not idle:
                # The held loop resumed, or a prompt typed in the window runs: that
                # loop's own idle is asked.
                self._settle_hold(hold_mid)
            elif hold_mid in by_id:
                replied_done = any(
                    i.get("role") == "assistant" and i.get("parentID") == hold_mid
                    and (i.get("time") or {}).get("completed") for i in infos)
                if replied_done:
                    # Its held turn has already run to its idle, asked again below.
                    self._settle_hold(hold_mid)
                else:
                    # Taken, but its loop has not resumed yet.
                    held = True
            elif hold_uncertain:
                # Never admitted: the held post failed, so this idle ends the
                # turn with no second ask.
                self._drop_hold(hold_mid)
                hold_failed = True
            else:
                # Answered 204 and not written yet: the server took it.
                held = True
        if idle and not hold_failed:
            with self._lock:
                open_turn = self._turn_id
                was_held = self._stop_held
                hold_pending = self._hold_mid is not None
            if open_turn is not None and hold_pending:
                # A held post the server took has not resumed its loop yet.
                held = True
            elif open_turn is not None:
                if last:
                    with self._lock:
                        self._last = _brief(last)
                held = self._attempt_hold(open_turn, sid, held_before=was_held)
        with self._lock:
            self._reconcile_wanted = False
            post = self._post
            replied = None
            if post is not None:
                if post.mid in by_id:
                    post.admitted, post.uncertain = True, False
                    self._seen_users.add(post.mid)
                    replied = next((i for i in infos if i.get("role") == "assistant"
                                    and i.get("parentID") == post.mid), None)
                elif post.uncertain:
                    # Never admitted: it never ran, so it goes in again.
                    self._post = None
                    retry, post = post.delivery, None
            if last and self._turn_id is not None:
                self._last = _brief(last)
            if not idle and not self._busy:
                self._open_turn_locked()
            if post is not None and replied is not None:
                if self._turn_id is None:
                    # Its whole turn ran while the stream was cut.
                    self._post = None
                    self._turn_id, self._turns = post.mid, self._turns + 1
                    self._seen_users.add(post.mid)
                    self.endpoint.turn_started(post.mid, post.delivery.id)
                    self._last = _brief(last)
                elif self._held:
                    self._tie_locked(post)
            if idle and not held:
                self._busy = False
                self._end_turn_locked(outcome_of(self._last, errored=self._errored))
                post = self._post
                if post is not None and post.admitted:
                    self._post = None
                    self.endpoint.lost(post.delivery.id, "untied: the session is idle "
                                       "and no reply to the posted message was seen")
            self._ready = True
            self._changed.notify_all()
        if retry is not None:
            self.submit(retry)
        if self.asks is not None:
            self._answer_open_asks(sid)

    # -- events --------------------------------------------------------------------------

    @staticmethod
    def tool_points() -> dict[str, bool]:
        """Both points where turns' plugin placed for this process's environment is this
        turns' own and names this environment's ping (`opencode_plugin.points`), else
        neither: the plugin hands the host each call before and after it runs. In the
        host this is the environment its server runs in; in the doctor, the doctor's.
        OpenCode 1 and 2 alike: on 2 the plugin's `execute.after` hook adds the text to
        the call's result."""
        from .opencode_plugin import points

        read = points()
        return {"pre": read["pre"], "after": read["after"]}

    def owns_session(self, session_id) -> bool:
        """Whether a tool hook from `session_id` is this host's: its session's own or a
        child session the stream announced."""
        with self._lock:
            return isinstance(session_id, str) and bool(session_id) and (
                session_id == self.session_id or session_id in self._children)

    def foreign_hook(self, event, session_id) -> None:
        with self._lock:
            if session_id in self._foreign:
                return
            self._foreign.add(session_id)
        log.info("left %s from another OpenCode session %r to the guards-only ping "
                 "(logged once per session)", event, session_id)

    def pre_tool(self, frame: dict) -> dict:
        """A call before it runs: match it against the guard table, run the judges and
        answer `deny`, or nothing; OpenCode has no channel for their allow lines before
        a call."""
        from .guards import ToolCall
        from .guards.run import decide

        tool = frame.get("tool_name")
        if self.guards is None or not isinstance(tool, str) or not tool:
            return {}
        agent_id = frame.get("agent_id") or None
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
        cwd = frame.get("cwd")
        call = ToolCall(self.name, self.session_id, agent_id, tool,
                        frame.get("tool_use_id") or None, given,
                        cwd if isinstance(cwd, str) and os.path.isabs(cwd) else self.cwd,
                        None, self.endpoint.env)
        answer = self.guards.ask(call, decision.ask)
        return {"deny": answer.deny} if answer.deny is not None else {}

    def post_tool(self, frame: dict) -> dict:
        """A call that ran: ask the `after-tool` rows the floor lets through and answer
        their text as `context`, which the plugin appends to the tool's output."""
        tool = frame.get("tool_name")
        if not isinstance(tool, str) or not tool or not self.endpoint.floors.rows:
            return {}
        session_id = frame.get("session_id")
        agent_id = None if session_id == self.session_id else session_id
        rows = None
        context = self.context_tokens()
        if agent_id is None and context is not None:
            rows = [rid for rid, floor in self.endpoint.floors.values().items()
                    if context >= floor]
            if not rows:
                return {}
        text = self.endpoint.after_tool(tool, tool_use_id=frame.get("tool_use_id") or None,
                                        agent_id=agent_id, point="after", rows=rows)
        return {"context": text} if text else {}

    def on_event(self, event: dict) -> None:
        if self.wire.major == 2:
            self._on_event_2(event)
            return
        kind = event.get("type")
        props = event.get("properties") or {}
        compacted = False
        ask = None
        idle_hit = False
        follow: tuple[str, str | None] | None = None
        with self._lock:
            sid = self.session_id
            if kind in (PERMISSION_ASKED, QUESTION_ASKED):
                ask = self._ask_of(kind, props, sid)
            elif kind == "session.created":
                info = props.get("info") or {}
                parent, child = info.get("parentID"), info.get("id")
                if isinstance(child, str) and child and parent is not None and (
                        parent == sid or parent in self._children):
                    self._children.add(child)
                elif (isinstance(child, str) and child and parent is None
                        and child != sid and child not in self._own_sessions):
                    if self._created_noted is not None:
                        self._created_noted.append(child)
                    elif self.window is not None:
                        follow = (child, self._follow_locked(child))
            elif kind == "session.updated":
                info = props.get("info") or {}
                parent, child = info.get("parentID"), info.get("id")
                if isinstance(child, str) and child and parent is not None and (
                        parent == sid or parent in self._children):
                    self._children.add(child)
            elif kind == "message.updated":
                info = props.get("info") or {}
                if info.get("sessionID") == sid:
                    self._on_message(info)
            elif kind == "session.status" and props.get("sessionID") == sid:
                if (props.get("status") or {}).get("type") == "idle":
                    idle_hit = True
                else:
                    if self._hold_mid is not None:
                        # The held loop resumed, or a prompt typed in the window
                        # runs: that loop's own idle is asked.
                        self._settle_hold_locked()
                    if not self._busy:
                        self._open_turn_locked()
            elif kind == "session.idle" and props.get("sessionID") == sid:
                idle_hit = True
            elif kind == "session.error" and props.get("sessionID") == sid:
                if self._turn_id is not None:
                    self._errored = True
            elif kind == "session.compacted" and props.get("sessionID") == sid:
                compacted = True
            self._changed.notify_all()
        if follow is not None:
            new_id, lost_id = follow
            if lost_id is not None:
                self.endpoint.lost(lost_id, "moved")
            self._ready_event("clear", new_id)
        if idle_hit:
            self._handle_idle()
        if compacted:
            # Manual or automatic: `Ready(compact)`. An automatic compaction runs inside
            # the busy loop, so the open turn stays open.
            self._ready_event("compact", sid)
        if ask is not None:
            threading.Thread(target=self._answer_ask, args=ask, daemon=True,
                             name="turns-opencode-ask").start()

    # -- asks ----------------------------------------------------------------------------

    def _ask_of(self, kind: str, props, sid: str | None) -> tuple | None:
        """An ask the host answers now, as `(kind, request id, session id, what)`; None
        when the host answers no asks, for an ask of another session than this one or a
        child it announced, and for one already answered. Called under the lock."""
        if self.asks is None or sid is None or not isinstance(props, dict):
            return None
        request_id, owner = props.get("id"), props.get("sessionID")
        if not isinstance(request_id, str) or not request_id:
            return None
        if owner != sid and owner not in self._children:
            return None
        key = f"{kind}/{request_id}"
        if key in self._asks_done:
            return None
        self._asks_done[key] = None
        while len(self._asks_done) > ASKS_REMEMBERED:
            del self._asks_done[next(iter(self._asks_done))]
        if kind == PERMISSION_ASKED:
            patterns = props.get("patterns")
            patterns = ", ".join(str(p) for p in patterns) if isinstance(
                patterns, list) else ""
            what = f"{props.get('permission')} ({patterns})" if patterns else str(
                props.get("permission"))
        else:
            what = "a question"
        return kind, request_id, owner, what

    def _answer_ask(self, kind: str, request_id: str, owner: str, what: str) -> None:
        """Answer one ask: a permission ask with `asks`, a question with a rejection.
        One that could not be answered is read again at the next reconcile."""
        http = self.http
        if http is None or self._stop.is_set():
            return
        method = "POST"
        if self.wire.major == 2:
            method, path, body, answer = self._ask_request_2(kind, request_id, owner)
        elif kind == PERMISSION_ASKED:
            answer = self.asks
            path, body = self.wire.permission_reply(request_id, self.asks)
        else:
            answer = "reject"
            path, body = self.wire.question_reject(request_id)
        try:
            code, text = http.request(method, path, body)
        except (Unreachable, NoAnswer) as exc:
            log.warning("the ask %s (%s) of session %s had no answer sent: %s; the next "
                        "reconcile reads it again", request_id, what, owner, exc)
            self._ask_again(kind, request_id)
            return
        if 200 <= code < 300 and not _json_or_empty(text):
            log.warning("the OpenCode server answered %s with a page, not JSON (no such "
                        "route): the ask %s (%s) of session %s is left waiting", path,
                        request_id, what, owner)
            return
        if 200 <= code < 300:
            log.info("answered the ask %s of session %s, %s: %s", request_id, owner, what,
                     answer)
            return
        if code == 404 or (code == 409 and self.wire.major == 2):
            log.info("the ask %s (%s) of session %s was no longer open", request_id, what,
                     owner)
            return
        log.warning("answering the ask %s (%s) of session %s answered %s: %s; the next "
                    "reconcile reads it again", request_id, what, owner, code,
                    str(text or "").strip()[:300])
        self._ask_again(kind, request_id)

    def _ask_2_locked(self, fact, sid: str | None) -> tuple | None:
        """An OpenCode 2 ask the host answers now, as `_ask_of`'s tuple; None when the
        host answers no asks, for another session's ask, for one already answered, and
        while the feature that answers it is off. Called under the lock."""
        if self.asks is None or sid is None:
            return None
        owner = fact.session
        if owner != sid and owner not in self._children:
            return None
        if ("permissions" if fact.reason == "permission" else "forms") in self.off:
            log.warning("the %s %s of session %s is left waiting: OpenCode %s has no "
                        "route to answer it", fact.reason, fact.id, owner, self.version)
            return None
        key = f"{fact.reason}/{fact.id}"
        if key in self._asks_done:
            return None
        self._asks_done[key] = None
        while len(self._asks_done) > ASKS_REMEMBERED:
            del self._asks_done[next(iter(self._asks_done))]
        return fact.reason, fact.id, owner, fact.detail or fact.reason

    def _ask_request_2(self, kind: str, request_id: str, owner: str) -> tuple:
        """`(method, path, body, answer)` of an OpenCode 2 ask's answer. A refusal
        always carries a message, so the model goes on instead of the turn being
        interrupted; a form is deleted with the same message."""
        if kind == "permission":
            message = NOBODY if self.asks == "reject" else None
            path, body = self.wire.permission_reply_2(owner, request_id, self.asks,
                                                      message)
            return "POST", path, body, self.asks
        return "DELETE", self.wire.form_cancel(owner, request_id, NOBODY), None, "reject"

    def _answer_open_asks_2(self, sid: str | None) -> None:
        """Answer the open asks OpenCode 2 lists for this session and the children the
        stream announced, which the stream may have missed. A list that can't be read
        is passed over."""
        from .opencode_wire import ask_fact

        with self._lock:
            sessions = [sid, *sorted(self._children)] if sid else []
        for session in sessions:
            for reason, feature, path in self.wire.open_asks(session):
                if feature in self.off:
                    continue
                try:
                    status, body = self.http.json("GET", path)
                except (Unreachable, NoAnswer) as exc:
                    log.warning("the open asks could not be read (%s): %s", path, exc)
                    continue
                records = self.wire.data(body) if status == 200 else None
                for record in records if isinstance(records, list) else ():
                    fact = ask_fact(reason, record)
                    if fact is None:
                        continue
                    with self._lock:
                        ask = self._ask_2_locked(fact, sid)
                    if ask is not None:
                        self._answer_ask(*ask)

    def _learn_children(self, http: Http, sid: str | None) -> None:
        """Learn the session's children, and theirs, from the server, every page of
        them, so an ask of a subagent the stream never announced is answered. A list
        that can't be read is passed over, logged: the stream's word stands."""
        if not sid:
            return
        todo, seen = [sid], {sid}
        while todo:
            parent = todo.pop()
            cursor = None
            for _ in range(MESSAGE_PAGES):
                try:
                    status, body = http.json("GET", self.wire.children(parent,
                                                                       cursor=cursor))
                except (Unreachable, NoAnswer) as exc:
                    log.warning("the children of %s could not be read: %s", parent, exc)
                    break
                page = self.wire.data(body) if status == 200 else None
                if not isinstance(page, list):
                    log.warning("the children of %s could not be read: it answered %s",
                                parent, status)
                    break
                for child in page:
                    child_id = child.get("id") if isinstance(child, dict) else None
                    if isinstance(child_id, str) and child_id and child_id not in seen:
                        seen.add(child_id)
                        todo.append(child_id)
                cursor = ((body.get("cursor") or {}).get("next")
                          if isinstance(body.get("cursor"), dict) else None)
                if not page or not cursor:
                    break
        with self._lock:
            if self.session_id == sid:
                self._children |= seen - {sid}

    def _ask_again(self, kind: str, request_id: str) -> None:
        with self._lock:
            self._asks_done.pop(f"{kind}/{request_id}", None)
            self._reconcile_wanted = True

    def _answer_open_asks(self, sid: str | None) -> None:
        """Answer the open asks the server lists for this session and its children, which
        the stream may have missed. A list that can't be read is passed over."""
        for kind, path in self.wire.ask_lists:
            try:
                status, body = self.http.json("GET", path)
            except (Unreachable, NoAnswer) as exc:
                log.warning("the open asks could not be read (%s): %s", path, exc)
                continue
            if status != 200 or not isinstance(body, list):
                continue
            for props in body:
                with self._lock:
                    ask = self._ask_of(kind, props, sid)
                if ask is not None:
                    self._answer_ask(*ask)

    def context_tokens(self) -> int | None:
        """The session's context, in tokens, from its last assistant message that gave
        one; None before the first."""
        with self._lock:
            return self._context

    def _ready_event(self, source: str, sid: str | None, *,
                     on_raised=None) -> None:
        """`Ready`. The listeners' context at `startup` waits for the first delivery
        (`_prompted`); at any other source it goes into the session at once
        (`_give_context`). `on_raised` runs once the listeners answered and their
        context was posted or kept. The guard table is read again at each ready but the
        start's, which `_serve_hooks` read."""
        if source != "startup" and self.guards is not None:
            self.guards.reload()
        context = self.endpoint.ready(source, sid)
        if context and source == "startup":
            with self._lock:
                self._start_context = context
        elif context:
            self._give_context(source, context)
        if on_raised is not None:
            on_raised()

    def _give_context(self, source: str, context: str) -> None:
        """Post the listeners' context at `source` into the idle session as one prompt
        with no reply and one synthetic text part, under a message id the host keeps as
        its own. A busy session, or a post that fails, keeps it for the next delivery."""
        if self.wire.major == 2:
            with self._lock:
                self._text_due = _joined(self._text_due, context)
            log.info("the listeners' context at %s (%d characters) waits for the "
                     "person's next prompt", source, len(context))
            self._place_text()
            return
        with self._lock:
            sid, http, ready = self.session_id, self.http, self._ready
        posted = False
        if ready and http is not None and sid:
            posted = self._post_no_reply(http, sid, context)
        if posted:
            log.info("the listeners' context at %s (%d characters) went into session %s "
                     "with no reply", source, len(context), sid)
            return
        with self._lock:
            self._start_context = (context if self._start_context is None else
                                   f"{self._start_context}\n\n{context}")
        log.info("the listeners' context at %s (%d characters) waits for the next "
                 "delivery", source, len(context))

    def _place_text(self) -> None:
        """On OpenCode 2, put the text due at a clear or a compaction into the idle
        session's inbox: one synthetic item (`steer`, `resume: false`) under a marked
        id, which starts nothing and goes in with the next prompt the person types. A
        text already waiting there is taken out and goes in front of it, under the new
        id. A busy session leaves the text due: it is placed when the execution has
        ended, unless a delivery of the host's takes it first. A post with no answer may
        have put it there, so it counts as waiting; one the server refused leaves it
        due."""
        with self._texting:
            with self._lock:
                sid, http, ready = self.session_id, self.http, self._ready
                if self._text_due is None or not ready or http is None or not sid:
                    return
            try:
                status, body = http.json("GET", self.wire.status)
            except (Unreachable, NoAnswer) as exc:
                log.warning("the session's status could not be read before its text: %s",
                            exc)
                return
            with self._lock:
                if (not self.wire.idle(status, body, sid) or self._turn_id is not None
                        or self._busy or self._post is not None
                        or sid != self.session_id or self._created_noted is not None):
                    return
                text, self._text_due = self._text_due, None
                old, self._text = self._text, None
                mid = self.wire.mint_id()
                self._own_mids.add(mid)
            if old is not None:
                self._take_out(http, old)
                if old.sid == sid:
                    text = _joined(old.text, text)
            try:
                code, answer = http.request("POST", self.wire.synthetic(sid),
                                            self.wire.synthetic_body(mid, text))
            except (Unreachable, NoAnswer) as exc:
                log.warning("the session's text had no answer (%s): it may wait in the "
                            "inbox", exc)
                code, answer = None, None
            with self._lock:
                if code is not None and not 200 <= code < 300:
                    log.warning("the session's text was refused (%s): it waits for the "
                                "next delivery", code)
                    self._text_due = _joined(text, self._text_due)
                    return
                self._text = _Text(sid, mid, text)
            log.info("the session's text (%d characters) waits in its inbox as %s",
                     len(text), mid)

    def _take_out(self, http: Http, waiting: _Text) -> None:
        """Delete a text of the host's from its inbox; one whose delete is unconfirmed is
        given up, so a sweep deletes it."""
        gone, answer = self._delete_2(http, waiting.sid, waiting.mid)
        if not gone:
            log.warning("the session's text %s could not be taken out of the inbox (%s); "
                        "it is tried again", waiting.mid, answer)
            with self._lock:
                self._given_up.append(_GivenUp(waiting.sid, waiting.mid))
                self._reconcile_wanted = True

    def _take_texts(self) -> str | None:
        """On OpenCode 2, the text due or waiting at a clear or a compaction, for the
        host's own post, which comes first: one waiting in the inbox is taken out there
        and goes in front of the post's text instead. Delivered in that instant, the
        model reads it twice, which does no harm."""
        with self._texting:
            with self._lock:
                due, self._text_due = self._text_due, None
                waiting, self._text = self._text, None
                sid, http = self.session_id, self.http
            if waiting is None:
                return due
            if http is not None:
                self._take_out(http, waiting)
            return _joined(waiting.text if waiting.sid == sid else None, due)

    def _post_no_reply(self, http: Http, sid: str, text: str) -> bool:
        """One status read and a no-reply post into an idle `sid`; whether the server
        took it."""
        try:
            status, body = http.json("GET", self.wire.status)
        except (Unreachable, NoAnswer) as exc:
            log.warning("the session's status could not be read before the start "
                        "text: %s", exc)
            return False
        mid = self.wire.mint_id()
        with self._lock:
            if (not self.wire.idle(status, body, sid) or self._turn_id is not None
                    or self._busy or self._post is not None or sid != self.session_id):
                return False
            self._own_mids.add(mid)
        try:
            code, _answer = http.request("POST", self.wire.prompt(sid),
                                         self.wire.no_reply_body(mid, text))
        except (Unreachable, NoAnswer) as exc:
            log.warning("the start text's post had no answer: %s", exc)
            return False
        if 200 <= code < 300:
            return True
        log.warning("the start text's post answered %s", code)
        return False

    def _on_message(self, info: dict) -> None:
        mid = info.get("id")
        post = self._post
        if info.get("role") == "user":
            if mid is not None and mid in self._own_mids:
                return                  # the host's own start text: no turn's
            if mid is not None and mid in self._held_mids:
                if mid == self._hold_mid:
                    self._settle_hold_locked()
            elif mid is not None and mid not in self._seen_users:
                self._seen_users.add(mid)
                self._last_user = mid
            if post is not None and mid == post.mid:
                post.admitted = True
            return
        if info.get("role") != "assistant":
            return
        context = _context_of(info)
        if context is not None:
            self._context = context
        if self._turn_id is None:
            if (info.get("time") or {}).get("completed"):
                # A finished reply's late update (the server sends the last one twice):
                # its turn has ended, and it opens none.
                return
            # A reply being written is a running loop, whether or not its busy status
            # came first.
            self._open_turn_locked()
        if not self._last or str(mid) >= str(self._last.get("id") or ""):
            self._last = _brief(info)
        if post is not None and info.get("parentID") == post.mid:
            post.admitted = True
            if self._held:
                self._tie_locked(post)

    def _follow_locked(self, new_id: str) -> str | None:
        """Follow a window's new session, under the lock: the open turn ends
        `aborted`, the session tree is rooted at `new_id`, and the id of a delivery
        posted into the old session and not yet tied is returned for its `Lost`,
        or None."""
        lost_id = None
        post = self._post
        if post is not None:
            lost_id = post.delivery.id
            self._post = None
        if self._turn_id is not None:
            self._end_turn_locked("aborted")
        self.session_id = new_id
        if self._text is not None and self._text.sid != new_id:
            # It waited for the person there: the old session's sweep takes it out.
            self._text = None
        self._children.clear()
        self._busy = False
        self._last = {}
        self._errored = False
        self._last_user = None
        self._context = None
        self._settle_hold_locked()
        return lost_id

    def _handle_idle(self) -> None:
        """An idle of the main loop, outside the lock: ask the stop handler first;
        a hold keeps the turn open, else the turn ends. The server publishes both
        `session.status` idle and `session.idle` for one idle; the second finds
        the hold pending, another thread asking at this idle, or no open turn,
        and does nothing."""
        with self._lock:
            if (self._turn_id is None or self._hold_mid is not None
                    or self._stop_asking):
                return
            turn_id, held_before = self._turn_id, self._stop_held
            sid = self.session_id
        if self._attempt_hold(turn_id, sid, held_before=held_before):
            return
        with self._lock:
            if self._turn_id != turn_id or self._hold_mid is not None:
                return
            self._busy = False
            self._end_turn_locked(outcome_of(self._last, errored=self._errored))
            post = self._post
            if post is not None and post.admitted:
                self._post = None
                lost_id = post.delivery.id
            else:
                lost_id = None
        if lost_id is not None:
            self.endpoint.lost(lost_id, "untied: the session went idle with no "
                               "reply to the posted message")

    def _hold_answers(self, turn_id: str, sid: str | None, *,
                      held_before: bool) -> list[str]:
        """The endpoint's answer for one idle, after its report, listener and handler
        walk, as the held post's one entry."""
        task_types: tuple | None = ()
        if self.wire.major == 2:
            shells = self._running_shells()
            task_types = None if shells is None else tuple("shell" for _ in shells)
        facts = StopFacts(turn_id=turn_id, session_id=sid,
                          stop_hook_active=held_before, task_types=task_types, crons=0)
        answer = self.endpoint.on_stop(facts)
        return [answer] if answer else []

    def _attempt_hold(self, turn_id: str, sid: str | None, *, held_before: bool) -> bool:
        """Ask at one idle and post its answers as one held post. True when the
        turn was held, or another thread is asking at this idle and settles it.
        A failed post is logged and reads as no hold."""
        with self._lock:
            if (self._turn_id != turn_id or self._hold_mid is not None
                    or self._stop_asking):
                return True
            self._stop_asking = True
        answers = self._hold_answers(turn_id, sid, held_before=held_before)
        if not answers:
            return False
        return self._post_hold(turn_id, sid, answers)

    def _post_hold(self, turn_id: str, sid: str | None, answers: list[str]) -> bool:
        """Post every answer given for one idle as one prompt of the same turn,
        under a minted message id. True when the server took it, or may have
        taken it and a reconcile will say."""
        text = "\n\n".join(a for a in answers if a)
        if not text or sid is None:
            return False
        mid = self.wire.mint_id()
        held = _Post(None, mid, text, sid=sid, at=time.time() * 1000, sending=True)
        with self._lock:
            if (self._turn_id != turn_id or self._stop.is_set()
                    or self.session_id != sid):
                return False
            http = self.http
            if http is None:
                return False
            self._stop_held = True
            self._hold_mid = mid
            self._held_mids.add(mid)
            if self.wire.major == 2:
                self._hold_post = held
        try:
            code, answer = http.request("POST", self.wire.prompt(sid),
                                        self.wire.prompt_body(mid, text))
        except Unreachable as exc:
            log.warning("the held post for turn %s found no server: %s; the turn "
                        "ends", turn_id, exc)
            held.sending = False
            self._drop_hold(mid)
            return False
        except NoAnswer as exc:
            log.warning("the held post for turn %s had no answer: %s; the "
                        "session's messages will say whether it was admitted",
                        turn_id, exc)
            code, answer = None, str(exc)
        if code is None or (self.wire.major == 2 and code >= 500):
            # It may have gone in: the session's messages and its inbox decide.
            with self._lock:
                held.uncertain, held.answer = True, str(answer or "")[:300]
                if self._hold_mid == mid:
                    self._hold_uncertain = True
                    self._reconcile_wanted = True
            self._after_post(held)
            return True
        if 200 <= code < 300:
            self._after_post(held)
            return True
        log.warning("the held post for turn %s answered %s; the turn ends",
                    turn_id, code)
        held.sending = False
        self._drop_hold(mid)
        return False

    def _drop_hold(self, mid: str) -> None:
        """The held post `mid` failed: no held post waits. The asking thread ends
        the turn, which clears its claim on this idle."""
        with self._lock:
            self._held_mids.discard(mid)
            if self._hold_mid == mid:
                self._hold_mid, self._hold_uncertain = None, False
                self._hold_post = None

    def _settle_hold(self, mid: str) -> None:
        """`_settle_hold_locked` for the held post `mid`, if it still waits."""
        with self._lock:
            if self._hold_mid == mid:
                self._settle_hold_locked()

    def _settle_hold_locked(self) -> None:
        """The held post's loop resumed, the post failed, or its turn ended: no held
        post waits, and the next idle is asked. Called under the lock."""
        self._hold_mid = None
        self._hold_uncertain = False
        self._hold_post = None
        self._stop_asking = False

    def _open_turn_locked(self) -> None:
        self._busy = True
        if self._turn_id is not None:
            return
        self._turns += 1
        turn_id = self._last_user or f"turn-{self.endpoint.nonce}-{self._turns}"
        self._last_user = None
        self._turn_id, self._errored, self._last = turn_id, False, {}
        self._stop_held = False
        self._settle_hold_locked()
        post = self._post
        if post is None:
            self._held = False
            self.endpoint.turn_started(turn_id, None)
        else:
            # Which delivery took it is known only once a reply names its parent.
            self._held = True
            self.endpoint.turn_started(turn_id, held=True)

    def _tie_locked(self, post: _Post) -> None:
        self._held = False
        self._post = None
        self.endpoint.turn_tied(self._turn_id, post.delivery.id)

    def _end_turn_locked(self, outcome: str) -> None:
        turn_id = self._turn_id
        if turn_id is None:
            return
        if self._held:
            self._held = False
            self.endpoint.turn_released(turn_id)
        self._turn_id = None
        self._stop_held = False
        self._settle_hold_locked()
        self.endpoint.turn_ended(turn_id, outcome)

    # -- OpenCode 2 ----------------------------------------------------------------------

    def _wait_guards(self) -> None:
        """Before the first post on OpenCode 2: wait, at most `guards_wait` seconds, until
        `GET /api/plugin` shows turns' guards active. When they failed, or the time ran
        out, log that and go on, as an unplaced plugin does."""
        from .opencode_plugin import points as plugin_points

        if not plugin_points()["pre"]:
            return
        deadline = time.monotonic() + self._guards_wait
        while not self._stop.is_set():
            try:
                status, body = self.http.json("GET", self.wire.plugins, timeout=2.0)
            except (Unreachable, NoAnswer):
                status, body = None, None
            state = _guards_state(self.wire.data(body) if status == 200 else None)
            if state == "active":
                log.info("turns' guards are active in OpenCode %s", self.version)
                return
            if state is not None:
                log.warning("turns' guards failed in OpenCode %s (%s): the session goes "
                            "on unguarded", self.version, state)
                return
            if time.monotonic() >= deadline:
                log.warning("turns' guards were not active in OpenCode %s after %gs: the "
                            "session goes on", self.version, self._guards_wait)
                return
            self._stop.wait(0.1)

    def _on_event_2(self, event: dict) -> None:
        """One OpenCode 2 event, read as its fact (`opencode_wire.fact_of`)."""
        fact = self.wire.fact(event)
        if fact is None:
            return
        ended = None
        lost = None
        follow: tuple[str, str | None] | None = None
        given_up = None
        hold_given_up = None
        hold_gone = False
        compacted = False
        compact_failed = None
        ask = None
        with self._lock:
            sid = self.session_id
            if fact.kind in ("new session", "forked") or (
                    fact.session == sid and fact.kind != "ask"):
                self._said += 1
            if fact.kind == "child":
                if fact.session == sid or fact.session in self._children:
                    self._children.add(fact.id)
            elif fact.kind in ("new session", "forked"):
                given_up, hold_given_up = self._post, self._hold_post
                follow = self._new_session_locked(fact, sid)
            elif fact.kind == "ask":
                ask = self._ask_2_locked(fact, sid)
            elif fact.session != sid:
                pass
            elif fact.kind == "busy":
                self._busy = True
            elif fact.kind == "enqueued":
                self._items[fact.id] = fact.detail or "user"
                # Posted again: the stream's order puts any `cancelled` of the host's
                # own delete before this.
                self._cancelling.discard(fact.id)
            elif fact.kind == "delivered":
                if self._text is not None and self._text.mid == fact.id:
                    self._text = None           # in the transcript
                self._delivered_locked(fact.id)
            elif fact.kind == "cancelled":
                self._items.pop(fact.id, None)
                post = self._post
                if fact.id in self._cancelling:
                    self._cancelling.discard(fact.id)
                elif self._text is not None and self._text.mid == fact.id:
                    self._text = None           # taken out in the window
                elif post is not None and post.mid == fact.id:
                    # Taken back in the window.
                    self._post = None
                    lost = (post.delivery.id, "cancelled: taken out of OpenCode's inbox "
                                              "in the window")
                elif self._hold_mid is not None and self._hold_mid == fact.id:
                    # The held post taken back in the window: its turn ends.
                    hold_gone = True
            elif fact.kind == "step":
                self._stepped = True
                self._finish = fact.detail
                if fact.error:
                    self._last_error = fact.error
                context = _context_of({"tokens": fact.tokens}) if fact.tokens else None
                if context is not None:
                    self._context = context
            elif fact.kind == "idle":
                self._busy = False
                if fact.error:
                    self._last_error = fact.error
                ended = fact
            elif fact.kind == "compacted":
                compacted = True
                if self._compacting is not None and self._compacting[1] == sid:
                    self._compacting = None
            elif fact.kind == "compact failed":
                if self._compacting is not None and self._compacting[1] == sid:
                    compact_failed = (self._compacting[0], fact.error)
                    self._compacting = None
            self._changed.notify_all()
        if lost is not None:
            self.endpoint.lost(*lost)
        if hold_gone:
            self._hold_ends(fact.id)
        if follow is not None:
            new_id, lost_id = follow
            self._let_go(sid, lost_id, given_up, hold_given_up)
            self._ready_event("clear", new_id)
        if ended is not None:
            self._execution_ended(ended)
        if compacted:
            self._ready_event("compact", sid)
        if compact_failed is not None:
            request_id, error = compact_failed
            self.endpoint.command_settled(request_id, Failed(
                f"OpenCode's compaction failed: {error or 'it gave no reason'}"))
        if ask is not None:
            threading.Thread(target=self._answer_ask, args=ask, daemon=True,
                             name="turns-opencode-ask").start()

    def _let_go(self, old_sid: str | None, lost_id: str | None,
                post: _Post | None, held: _Post | None = None) -> None:
        """The host followed the window to a new session: what it put in the old
        session's inbox is given up there and taken out. A delivery still out reads
        `Lost` once its end is shown: it went into the old session in that instant, or
        it was taken out and never runs; or, when it can't be taken out, that it may
        still run there."""
        self._shells_moved()
        if not old_sid:
            if lost_id is not None:
                self.endpoint.lost(lost_id, "moved")
            return
        if post is not None:
            self._give_up(old_sid, post, lost_id)
        elif lost_id is not None:
            self.endpoint.lost(lost_id, "moved")
        if held is not None:
            self._give_up(old_sid, held, None)
        try:
            self._sweep(sid=old_sid)
        except (OpenCodeOffline, Unreachable, NoAnswer) as exc:
            log.warning("the old session %s's inbox could not be swept: %s", old_sid, exc)
            with self._lock:
                self._reconcile_wanted = True

    def _new_session_locked(self, fact, sid) -> tuple | None:
        """A top-level session or a fork of the hosted one, under the lock: the window's
        person now works there, so the host follows it. The host's own sessions, its own
        fork at the start among them, are not followed."""
        new_id = fact.id
        if not new_id or new_id == sid or new_id in self._own_sessions:
            return None
        if fact.kind == "forked" and fact.session != sid:
            return None
        if self._created_noted is not None:
            self._created_noted.append(new_id)
            return None
        if self.window is None:
            return None
        return new_id, self._follow_locked(new_id)

    def _delivered_locked(self, item_id: str) -> None:
        """An inbox item went into the transcript, under the lock. A turn opens when a
        user or synthetic item is delivered and none is open, held while a post of the
        host's is out; the host's post is tied to a turn when its own id is delivered,
        and when that comes after a step ran in the open turn, the open turn ends as one
        nobody posted and the post's own turn opens at once. A compaction, and the host's
        own start text, open no turn; a held post stays in the turn it holds."""
        typed = self._items.pop(item_id, None)
        if typed in ("compaction", "move") or item_id in self._own_mids:
            return
        if item_id in self._held_mids:
            if item_id == self._hold_mid:
                if self._hold_post is not None:
                    self._hold_post.admitted = True
                self._settle_hold_locked()
            if self._turn_id is None:
                self._open_turn_2_locked(item_id)
            return
        post = self._post
        if post is not None and post.mid == item_id:
            post.admitted, post.uncertain = True, False
            if self._turn_id is not None and self._held and not self._stepped:
                self._tie_locked(post)
                return
            if self._turn_id is not None:
                self._end_turn_locked(self.wire.outcome(None, None, self._finish,
                                                        stepped=self._stepped))
            self._post = None
            self._open_turn_2_locked(item_id, post.delivery.id)
            return
        if self._turn_id is None:
            self._open_turn_2_locked(item_id)

    def _open_turn_2_locked(self, turn_id: str, delivery_id: str | None = None) -> None:
        """Open a turn named by the item that opened it, under the lock: tied to
        `delivery_id`, held while a post of the host's is out, else the person's."""
        self._turns += 1
        self._turn_id, self._errored, self._last = turn_id, False, {}
        self._stepped, self._finish = False, None
        self._stop_held = False
        self._settle_hold_locked()
        if delivery_id is not None:
            self._held = False
            self.endpoint.turn_started(turn_id, delivery_id)
        elif self._post is not None:
            self._held = True
            self.endpoint.turn_started(turn_id, held=True)
        else:
            self._held = False
            self.endpoint.turn_started(turn_id, None)

    def _execution_ended(self, fact) -> None:
        """An execution ended, however it ended: its turn is ended first, by its id and
        with its outcome, and only then is mail posted (`_end_execution`)."""
        with self._lock:
            turn_id = self._turn_id
            outcome = self.wire.outcome(fact.detail, fact.reason, self._finish,
                                        stepped=self._stepped)
        later = self._end_execution(turn_id, outcome, self._sweep_quietly)
        self._post_later(later)
        self._place_text()

    def _end_execution(self, turn_id: str | None, outcome: str,
                       sweep: Callable[[list], bool]) -> list:
        """The turn `turn_id`, whose execution ended with `outcome`, ends before any mail
        is posted: the stream's road and the reconcile's. While a delivery of the
        host's is still out, no turn took it: the ended turn is released and ends with
        its own outcome, and the stop walk isn't asked for it, since the mail runs next
        and the walk is asked at that turn's end. Else the stop walk is asked after the
        sweep, as at every end; a held post still in the inbox keeps its turn open. The
        sweep (`sweep(later)`, True when a held post was dropped) deletes what waits;
        the deliveries to post again are returned, for the caller to post."""
        with self._lock:
            out = (turn_id is not None and self._turn_id == turn_id
                   and self._post is not None and self._post.sid == self.session_id
                   and self._hold_mid is None)
            if out:
                self._busy = False
                self._end_turn_locked(outcome)
        later: list[_Post] = []
        dropped = sweep(later)
        if not out and turn_id is not None:
            self._turn_over(outcome, dropped=dropped, turn_id=turn_id)
        elif not out and dropped:
            with self._lock:
                outcome = self.wire.outcome(None, None, self._finish,
                                            stepped=self._stepped)
            self._turn_over(outcome, dropped=True)
        return later

    def _turn_over(self, outcome: str, *, dropped: bool = False,
                   turn_id: str | None = None) -> None:
        """The session is idle with a turn open: ask the stop handler, unless a held
        post still waits or one was just given up; a hold keeps the turn open, else it
        ends with `outcome`. With `turn_id`, only that turn."""
        with self._lock:
            wanted, (turn_id, held_before) = turn_id, (self._turn_id, self._stop_held)
            sid = self.session_id
            if turn_id is None or (self._hold_mid is not None and not dropped):
                return
            if wanted is not None and turn_id != wanted:
                return
        if not dropped and self._attempt_hold(turn_id, sid, held_before=held_before):
            return
        with self._lock:
            if self._turn_id != turn_id or (self._hold_mid is not None and not dropped):
                return
            self._busy = False
            self._end_turn_locked(outcome)

    def _hold_ends(self, mid: str) -> None:
        """The held post `mid` is gone, shown in neither the inbox nor the messages, or
        taken out in the window: its hold drops and its turn ends."""
        with self._lock:
            if self._hold_mid != mid:
                return
            outcome = self.wire.outcome(None, None, self._finish, stepped=self._stepped)
        self._drop_hold(mid)
        self._turn_over(outcome, dropped=True)

    def _sweep_quietly(self, later: list | None = None) -> bool:
        """`_sweep`, logging a server it can't reach; whether a held post was dropped."""
        try:
            return self._sweep(later=later)
        except (OpenCodeOffline, Unreachable, NoAnswer) as exc:
            log.warning("the inbox sweep could not run: %s", exc)
            with self._lock:
                self._reconcile_wanted = True
            return False

    # The rule on OpenCode 2: every step reads its answer, and "don't know" is never "no".

    def _own_locked(self, item_id: str, sid: str) -> _Post | None:
        """The host's posted delivery or held post under `item_id` in `sid`, while the
        host still wants it; else None. Under the lock."""
        for own in (self._post, self._hold_post):
            if own is not None and own.mid == item_id and own.sid == sid:
                if own is self._hold_post and self._hold_mid != item_id:
                    continue
                return own
        return None

    def _wanted_locked(self, own: _Post) -> bool:
        """Whether the host still wants `own`, in the session it hosts."""
        return (own.sid == self.session_id
                and (own is self._post or (own is self._hold_post
                                           and self._hold_mid == own.mid)))

    def _sweep(self, *, timeout: float | None = None, sid: str | None = None,
               later: list | None = None) -> bool:
        """Read the inbox and settle every item with turns' mark. The posted delivery and
        a held post are deleted and posted again under their id, once; at the next sweep
        they are deleted and end once their absence from the messages is shown, a
        delivery `Lost` with OpenCode's error, a held post dropping its hold. Any other
        marked item is deleted, and remembered when that fails. An item whose delete
        isn't answered 2xx or 404 may still be there. With `later`, a delivery is
        posted again by the caller, once its turn is settled. True when a held post was
        dropped. `sid` names another session than the hosted one, whose items the host
        has given up."""
        sid, http = sid or self.session_id, self.http
        if http is None or not sid:
            return False
        dropped = False
        with self._sweeping:
            self._clean_given_up(http, timeout=timeout)
            items = self._inbox_ids(http, sid, timeout=timeout)
            if items is None:
                raise OpenCodeOffline("the inbox could not be read")
            for item_id in items:
                if not self.wire.is_ours(item_id):
                    continue
                with self._lock:
                    own = self._own_locked(item_id, sid)
                    known = any(g.mid == item_id for g in self._given_up)
                    text = self._text
                    if text is not None and (text.mid, text.sid) == (item_id, sid) \
                            and sid == self.session_id:
                        continue                # waits for the person's next prompt
                if own is None:
                    if known:
                        continue                # `_clean_given_up` has it
                    gone, answer = self._delete_2(http, sid, item_id, timeout=timeout)
                    if gone:
                        log.info("deleted %s from the inbox: given up", item_id)
                    else:
                        log.warning("%s, given up, could not be deleted from the inbox "
                                    "(%s); it is tried again", item_id, answer)
                        with self._lock:
                            self._given_up.append(_GivenUp(sid, item_id))
                            self._reconcile_wanted = True
                    continue
                dropped |= self._settle_waiting(http, own, timeout=timeout, later=later)
        return dropped

    def _settle_waiting(self, http: Http, own: _Post, *, timeout=None,
                        later: list | None = None) -> bool:
        """`own` waits in its inbox: delete it, then post it again once, or end it.
        True when a held post was dropped."""
        gone, answer = self._delete_2(http, own.sid, own.mid, timeout=timeout)
        if not gone:
            # An inbox item still present after the failed delete can be taken out in
            # the window. Keep the mark if the delete may already have taken it out.
            inbox = self._inbox_ids(http, own.sid, timeout=timeout)
            with self._lock:
                own.uncertain = True
                if inbox is not None and own.mid in inbox:
                    self._cancelling.discard(own.mid)
                self._reconcile_wanted = True
            log.warning("could not confirm deleting %s (%s); the reconcile decides",
                        own.mid, answer)
            return False
        with self._lock:
            own.uncertain = True        # out of the inbox: posted again, or it ends
            again = not own.spent and not own.ending and own.tries < REPOSTS
            if not again:
                own.ending = True
        if not again:
            return self._end_own(http, own, timeout=timeout)
        if later is not None and own.delivery is not None:
            later.append(own)
            return False
        self._repost(http, own, timeout=timeout)
        return False

    def _post_later(self, later: Sequence[_Post]) -> None:
        """Post again what a sweep took out of the inbox, once the turn is settled; a
        failure there leaves the reconcile to decide."""
        http = self.http
        for own in later:
            if http is None:
                break
            try:
                self._repost(http, own)
            except OpenCodeOffline as exc:
                log.warning("posting %s again: %s", own.mid, exc)

    def _repost(self, http: Http, own: _Post, *, timeout=None) -> None:
        """Post `own` again under its id. Only a 2xx spends the one repost; any other
        answer, or none, leaves it unposted and uncertain, a try counted, and a reconcile
        asked for. A 4xx the first post would end the session with ends it here too."""
        with self._lock:
            if not self._wanted_locked(own):
                return                  # given up meanwhile: its delete is owed
            own.sending = True
        log.info("posting %s again under its id", own.mid)
        try:
            code, answer = http.request("POST", self.wire.prompt(own.sid),
                                        self.wire.prompt_body(own.mid, own.text),
                                        timeout=timeout)
        except (Unreachable, NoAnswer) as exc:
            code, answer = None, str(exc)
        if code is not None and 200 <= code < 300:
            with self._lock:
                own.spent, own.uncertain = True, False
            self._after_post(own)
            return
        with self._lock:
            own.tries += 1
            own.uncertain = True
            own.answer = (f"{code}: {str(answer or '').strip()[:200] or '(no body)'}"
                          if code is not None else str(answer))
            self._reconcile_wanted = True
        log.warning("posting %s again failed (%s); the reconcile decides", own.mid,
                    own.answer)
        if code is not None and 400 <= code < 500 and code not in (404, 409, 429):
            self._after_post(own)
            with self._lock:
                mine = own is self._post
                if mine:
                    self._post = None
            if mine and own.delivery is not None:
                self.endpoint.lost(own.delivery.id, f"untied: OpenCode refused it again "
                                                    f"({own.answer})")
            self._fatal(code, answer)
            return
        self._after_post(own)

    def _after_post(self, own: _Post) -> None:
        """A post of `own` came back: when the host gave it up meanwhile, or moved to
        another session, it goes on the list of items to delete (OpenCode 2)."""
        with self._lock:
            own.sending = False
            if self.wire.major != 2 or own.admitted or self._wanted_locked(own):
                return
            if not any(g.mid == own.mid for g in self._given_up):
                self._given_up.append(_GivenUp(own.sid or "", own.mid, at=own.at))
            self._reconcile_wanted = True
        threading.Thread(target=self._sweep_quietly, daemon=True,
                         name="turns-opencode-sweep").start()

    def _give_up(self, sid: str, own: _Post, delivery_id: str | None) -> None:
        """The host gave up `own` in `sid`: it is deleted there before anybody is told,
        and `delivery_id` reads `Lost` once its end is shown."""
        with self._lock:
            if any(g.mid == own.mid for g in self._given_up):
                return
            self._given_up.append(_GivenUp(sid, own.mid, delivery_id, own, at=own.at))
            self._reconcile_wanted = True

    def _clean_given_up(self, http: Http, *, timeout=None) -> None:
        """Delete each item the host gave up, and tell a delivery's end once it is
        shown: in the messages, or in neither the inbox nor the messages. One that can't
        be deleted after `REPOSTS` tries is told it may still run there. Under
        `_sweeping`."""
        with self._lock:
            pending = list(self._given_up)
        for gone_up in pending:
            if gone_up.post is not None and gone_up.post.sending:
                continue                # its post comes back first
            tell = None
            if not gone_up.deleted:
                gone, answer = self._delete_2(http, gone_up.sid, gone_up.mid,
                                              timeout=timeout)
                if gone:
                    gone_up.deleted = True
                else:
                    gone_up.fails += 1
                    if gone_up.fails < REPOSTS:
                        with self._lock:
                            self._reconcile_wanted = True
                        continue
                    log.warning("%s could not be taken out of the inbox of %s (%s): it "
                                "may still run there", gone_up.mid, gone_up.sid, answer)
                    tell = (f"moved: it could not be taken out of the old session's "
                            f"inbox ({answer}) and may still run there")
            if tell is None and gone_up.delivery_id is not None:
                found = self._found_2(http, gone_up.sid, gone_up.mid, gone_up.at,
                                      timeout=timeout)
                if found is None:
                    with self._lock:
                        self._reconcile_wanted = True
                    continue
                tell = ("moved: it went into the old session" if found
                        else "moved: taken out of the old session's inbox")
            with self._lock:
                if gone_up in self._given_up:
                    self._given_up.remove(gone_up)
            if tell is not None and gone_up.delivery_id is not None:
                self.endpoint.lost(gone_up.delivery_id, tell)

    def _blocked_locked(self, sid: str) -> bool:
        """Whether an item the host gave up may still wait in `sid`'s inbox, where a new
        post would start it."""
        return any(g.sid == sid and not g.deleted for g in self._given_up)

    def _end_own(self, http: Http, own: _Post, *, timeout=None) -> bool:
        """`own` is out of its inbox for good: it ends once the messages show it isn't
        there, a delivery `Lost`, a held post dropping its hold; there, it went in and
        is tied as delivered. True when a held post was dropped."""
        found = self._found_2(http, own.sid, own.mid, own.at, timeout=timeout)
        if found is None:
            with self._lock:
                self._reconcile_wanted = True
            return False
        if found:
            return False                # delivered in that instant: it ties itself
        with self._lock:
            error = own.answer or self._last_error or "no reason given"
            post = own if own is self._post else None
            if post is not None:
                self._post = None
            held = own is self._hold_post and self._hold_mid == own.mid
        if post is not None and post.delivery is not None:
            self.endpoint.lost(post.delivery.id,
                               f"untied: OpenCode did not take it in ({error})")
        if held:
            self._drop_hold(own.mid)
            return True
        return False

    def _delete_2(self, http: Http, sid: str, item_id: str, *,
                  timeout: float | None = None) -> tuple[bool, str]:
        """Delete one inbox item: (True, "") once it is out, by a 2xx or a 404; else
        (False, the answer), and its removal is unconfirmed."""
        with self._lock:
            self._cancelling.add(item_id)
        try:
            code, answer = http.request("DELETE", self.wire.inbox_item(sid, item_id),
                                        timeout=timeout)
        except (Unreachable, NoAnswer) as exc:
            return False, str(exc)
        if 200 <= code < 300 or code == 404:
            return True, ""
        return False, f"{code}: {str(answer or '').strip()[:200] or '(no body)'}"

    def _inbox_ids(self, http: Http, sid: str, *, timeout: float | None = None
                   ) -> list | None:
        """The ids in `sid`'s inbox; None when it can't be read."""
        try:
            status, body = http.json("GET", self.wire.inbox(sid), timeout=timeout)
        except (Unreachable, NoAnswer):
            return None
        items = self.wire.data(body) if status == 200 else None
        if not isinstance(items, list):
            return None
        return [item.get("id") if isinstance(item, dict) else None for item in items]

    def _messages_2(self, http: Http, sid: str, *, timeout: float | None = None,
                    want: Sequence[str] = (), since: float | None = None
                    ) -> tuple[list, bool]:
        """The session's messages newest first, page by page, and whether the reading
        shows that an id of `want` it lacks is not there: it found them all, or reached
        a message older than `since` (ms), or the session's first message. With neither
        `want` nor `since` one page is read. Reading `MESSAGE_PAGES` pages short of that
        shows nothing. `_SessionGone` for a 404 on the first page; `OpenCodeOffline` for
        any other read that fails."""
        found: list = []
        cursor = None
        for number in range(MESSAGE_PAGES):
            try:
                status, body = http.json("GET", self.wire.messages(sid, cursor=cursor),
                                         timeout=timeout)
            except (Unreachable, NoAnswer) as exc:
                raise OpenCodeOffline(f"reading the session's messages: {exc}") from exc
            if status == 404 and number == 0:
                raise _SessionGone(sid)
            page = self.wire.data(body) if status == 200 else None
            if not isinstance(page, list):
                raise OpenCodeOffline(f"reading the session's messages answered {status}")
            page = [m for m in page if isinstance(m, dict)]
            found.extend(page)
            ids = {m.get("id") for m in found}
            if not want and since is None:
                return found, True
            if want and all(w in ids for w in want):
                return found, True
            if since is not None and any(_created(m) < since for m in page):
                return found, True
            cursor = ((body.get("cursor") or {}).get("next")
                      if isinstance(body.get("cursor"), dict) else None)
            if not page or not cursor:
                # An empty page is the session's beginning, whatever cursor it gives.
                return found, True
        return found, False

    def _found_2(self, http: Http, sid: str, item_id: str, since: float, *,
                 timeout: float | None = None) -> bool | None:
        """Whether `item_id` is in `sid`'s messages: None when that can't be shown. A
        session that is gone holds nothing that can still run."""
        try:
            messages, shown = self._messages_2(http, sid, timeout=timeout,
                                               want=(item_id,), since=since)
        except _SessionGone:
            return False
        except OpenCodeOffline as exc:
            log.warning("whether %s went in can't be read yet: %s", item_id, exc)
            return None
        if any(m.get("id") == item_id for m in messages):
            return True
        return False if shown else None

    def _reconcile_2(self) -> None:
        """After the stream (re)opens on OpenCode 2, or a post had no answer: read the
        active list, the inbox and the messages, newest first. A reading is applied only
        when the stream said nothing of the session during it; after `RECONCILE_READS`
        readings overtaken, only what can't age is taken from it: an id in the messages
        was delivered. A post is tied when its id is a message; its turn is over when an
        `idle` message is newer than it, which carries the outcome. Then, in an idle
        session, the inbox is swept, a turn the reading shows ended is ended, and only
        then is a delivery posted again."""
        http = self.http
        with self._lock:
            self._reconcile_wanted = False      # what this one leaves open asks again
        with self._sweeping:
            self._clean_given_up(http)
        for reading in range(RECONCILE_READS):
            with self._lock:
                sid, turn, said = self.session_id, self._turn_id, self._said
                owns = [o for o in (self._post, self._hold_post)
                        if o is not None and o.sid == sid]
            try:
                status, body = http.json("GET", self.wire.status)
            except (Unreachable, NoAnswer) as exc:
                raise OpenCodeOffline(f"reconciling: {exc}") from exc
            running = self.wire.running(status, body)
            if running is None:
                raise OpenCodeOffline(f"the active list read answered {status}")
            inbox = self._inbox_ids(http, sid)
            if inbox is None:
                raise OpenCodeOffline("reconciling: the inbox could not be read")
            try:
                messages, shown = self._messages_2(
                    http, sid, want=tuple(o.mid for o in owns),
                    since=min((o.at for o in owns), default=None))
            except _SessionGone:
                self._fatal(404, "this launch's session is no longer on the server")
                return
            with self._lock:
                fresh = (self.session_id, self._turn_id, self._said) == (sid, turn, said)
            if fresh or reading == RECONCILE_READS - 1:
                break
            log.info("the stream spoke of the session during the reconcile's reads; "
                     "reading again")
        order = [m.get("id") for m in messages]
        idles = [n for n, m in enumerate(messages) if m.get("type") == "idle"]

        def done_after(mid) -> dict | None:
            # The newest idle message newer than `mid` (newest first: a lower index).
            at = order.index(mid)
            newer = [n for n in idles if n < at]
            return messages[newer[-1]] if newer else None

        def finish_before(n) -> tuple[str | None, bool]:
            reply = next((m for m in messages[n:] if m.get("type") == "assistant"), None)
            return (reply or {}).get("finish"), reply is not None

        lost = None
        decide: list[_Post] = []
        with self._lock:
            fresh = (self.session_id, self._turn_id, self._said) == (sid, turn, said)
            same = self.session_id == sid
            if fresh:
                self._busy = sid in running
            idle = same and not self._busy
            hold_mid = self._hold_mid if same else None
            if hold_mid is not None and hold_mid in order:
                self._settle_hold_locked()
            post = self._post if same else None
            if post is not None and post.sid == sid and post.mid in order:
                self._items.pop(post.mid, None)
                if post.restarted:
                    # Its server was lost after it went in, as on OpenCode 1.
                    self._post = None
                    lost = (post.delivery.id, "untied: the opencode server exited")
                else:
                    self._delivered_locked(post.mid)
                    over = done_after(post.mid)
                    if fresh and over is not None and self._turn_id == post.mid:
                        finish, stepped = finish_before(order.index(over.get("id")))
                        self._busy = False
                        self._end_turn_locked(self.wire.outcome(
                            over.get("outcome"), None, finish, stepped=stepped))
            elif post is not None and fresh:
                post.restarted = False
            for own in (self._post, self._hold_post) if same else ():
                if (own is not None and own.sid == sid and own.uncertain
                        and own.mid not in order and own.mid not in inbox
                        and not own.sending):
                    decide.append(own)
            open_turn = fresh and idle and self._turn_id is not None \
                and self._turn_id == turn
            if open_turn:
                last = messages[0] if messages else {}
                finish, stepped = finish_before(0)
                outcome = self.wire.outcome(last.get("outcome") if last.get(
                    "type") == "idle" else "succeeded", None, finish, stepped=stepped)
            self._changed.notify_all()
        if lost is not None:
            self.endpoint.lost(*lost)
        unshown = False

        def settle(later: list) -> bool:
            # The sweep, then what is in neither the inbox nor the messages: a held
            # post's hold drops, a delivery goes in again, or ends after its bound.
            # Unshown, the next reconcile looks.
            nonlocal unshown
            dropped = self._sweep(sid=sid, later=later) if idle else False
            for own in decide:
                if not fresh or not shown:
                    unshown = True
                    continue
                if own.delivery is None:
                    with self._lock:
                        mine = self._hold_post is own and self._hold_mid == own.mid
                    if mine:
                        self._drop_hold(own.mid)
                        dropped = True
                    continue
                if own.spent or own.ending or own.tries >= REPOSTS:
                    with self._lock:
                        own.ending = True
                    self._end_own(http, own)
                elif idle:
                    later.append(own)
                else:
                    unshown = True          # posted again once the session is idle
            return dropped

        # Ended first, by the stream's own road: mail posted after it opens a turn of
        # its own.
        later = self._end_execution(turn if open_turn else None,
                                    outcome if open_turn else "", settle)
        for own in later:
            self._repost(http, own)
        with self._lock:
            again = (any(o.uncertain for o in later) or unshown
                     or self._reconcile_wanted)
            self._reconcile_wanted = again
            self._ready = True
            self._changed.notify_all()
        if self.asks is not None:
            self._learn_children(http, sid)
            self._answer_open_asks_2(sid)
        if again:
            # Asked again after the supervisor's delay.
            raise OpenCodeOffline("reconciling: an item of the host's is not settled yet")

    def _running_shells(self) -> list | None:
        """The background shells running in the session's own folder (`GET /api/shell`
        with its `location`), but for those that ran when the host moved to another
        session: they are the old one's. None when they can't be read, or OpenCode
        lists none. A shell the host can't place counts as running."""
        http = self.http
        if http is None or "shells" in self.off:
            return None
        with self._lock:
            work_dir, old = self.session_dir or self.cwd, set(self._old_shells)
        try:
            status, body = http.json("GET", self.wire.shells_of(str(work_dir)),
                                     timeout=2.0)
        except (Unreachable, NoAnswer):
            return None
        shells = self.wire.data(body) if status == 200 else None
        if not isinstance(shells, list):
            return None
        return [s for s in shells if isinstance(s, dict) and s.get("status") == "running"
                and isinstance(s.get("id"), str) and s["id"] not in old]

    def _shells_moved(self) -> None:
        """The host moved to another session: the shells running now are the old
        one's. Unread, none is placed, and each counts for the new one."""
        shells = self._running_shells()
        if shells is None:
            return
        with self._lock:
            self._old_shells |= {s["id"] for s in shells}

    def _agents_2(self, http: Http, sid: str) -> Agents:
        """The child sessions, each `running` while the active list names it, and the
        running background shells. A read that fails is not complete, never none."""
        try:
            cstatus, children = http.json("GET", self.wire.children(sid), timeout=2.0)
            astatus, active = http.json("GET", self.wire.status, timeout=2.0)
        except (Unreachable, NoAnswer):
            return Agents((), complete=False, at=time.time())
        children = self.wire.data(children) if cstatus == 200 else None
        running = self.wire.running(astatus, active)
        if not isinstance(children, list) or running is None:
            return Agents((), complete=False, at=time.time())
        entries = []
        complete = True
        for child in children:
            child_id = child.get("id") if isinstance(child, dict) else None
            if not isinstance(child_id, str) or not child_id:
                complete = False
                continue
            title = child.get("title")
            entries.append(Agent(child_id, "subagent",
                                 "running" if child_id in running else "idle", None,
                                 title if isinstance(title, str) and title else None))
        shells = self._running_shells()
        if shells is None:
            complete = complete and "shells" in self.off
        for shell in shells or ():
            command = shell.get("command")
            entries.append(Agent(shell["id"], "shell", "running", final=False,
                                 description=command if isinstance(command, str)
                                 and command else None))
        return Agents(tuple(entries), complete, time.time())

    # -- the core's calls ----------------------------------------------------------------

    def live(self) -> Live:
        """The count derived from `agents()`. A window's prompt box can't be read, so
        `box` is None and `draft` is True while a window is open; with none there is no
        box, and `draft` is False."""
        return Live.of(self.agents(), draft=self.window is not None)

    def agents(self) -> Agents:
        """Subagents are the session's child sessions, read now: `running` while the
        status says busy or retrying (anything but idle), else `idle`. OpenCode sends no
        final notice, so `final` is None. A read that fails is not complete."""
        sid, http = self.session_id, self.http
        if not sid or http is None:
            return Agents((), complete=False, at=time.time())
        if self.wire.major == 2:
            return self._agents_2(http, sid)
        try:
            cstatus, children = http.json("GET", self.wire.children(sid), timeout=2.0)
            sstatus, status = http.json("GET", self.wire.status, timeout=2.0)
        except (Unreachable, NoAnswer):
            return Agents((), complete=False, at=time.time())
        if cstatus != 200 or sstatus != 200 or not isinstance(children, list) \
                or not isinstance(status, dict):
            return Agents((), complete=False, at=time.time())
        entries = []
        complete = True
        for child in children:
            child_id = child.get("id") if isinstance(child, dict) else None
            if not isinstance(child_id, str) or not child_id:
                complete = False          # a child turns cannot name: not whole
                continue
            state = "idle" if self.wire.idle(200, status, child_id) else "running"
            title = child.get("title")
            entries.append(Agent(child_id, "subagent", state, None,
                                 title if isinstance(title, str) and title else None))
        return Agents(tuple(entries), complete, time.time())

    def submit(self, delivery: Delivery) -> None:
        threading.Thread(target=self._submit, args=(delivery,), daemon=True,
                         name="turns-opencode-submit").start()

    def append(self, delivery: Delivery) -> None:
        # `can` holds no steer, so the core never calls this; refuse if it does.
        self.endpoint.on_refused(delivery.id, "unsupported")

    def command(self, request: CommandRequest) -> None:
        if request.name not in ("clear", "compact") or request.name not in self.can:
            self.endpoint.command_settled(request.id, Failed("unsupported"))
            return
        target = self._clear if request.name == "clear" else self._compact
        threading.Thread(target=target, args=(request,), daemon=True,
                         name=f"turns-opencode-{request.name}").start()

    def _clear(self, request: CommandRequest) -> None:
        """Create a session, show it in a window, and follow it with one
        `Ready(clear)`; settle every road."""
        with self._lock:
            sid, http, ready = self.session_id, self.http, self._ready
        if not ready or http is None or not sid:
            self.endpoint.command_settled(request.id, Refused("loading"))
            return
        if self.endpoint.command_entering(request.id) is not None:
            return
        try:
            status, body = http.json("GET", self.wire.status)
        except (Unreachable, NoAnswer) as exc:
            log.warning("the session's status could not be read before /clear: %s", exc)
            self.endpoint.command_settled(request.id, Refused("loading"))
            return
        with self._lock:
            busy = self._turn_id is not None or self._busy or self._post is not None
            if not busy and self.wire.idle(status, body, sid):
                self._created_noted = []
        if busy or not self.wire.idle(status, body, sid):
            self.endpoint.command_settled(request.id, Refused("busy-turn"))
            return
        new_id, failed = None, None
        try:
            code, made = http.json("POST", self.wire.sessions, {})
        except (Unreachable, NoAnswer) as exc:
            failed = f"creating the new session: {exc}"
        else:
            record = self.wire.session_of(made) if code == 200 else None
            if record is not None and isinstance(record.get("id"), str) and record["id"]:
                new_id = record["id"]
            else:
                failed = f"creating the new session answered {code}"
        if new_id is not None:
            with self._lock:
                self._own_sessions.add(new_id)
            if self.wire.major == 1:
                failed = self._select(http, new_id)
        if failed is not None:
            noted = self._end_create()
            self.endpoint.command_settled(request.id, Failed(failed))
            self._follow_noted(noted)
            return
        with self._lock:
            given_up, hold_given_up = self._post, self._hold_post
            lost_id = self._follow_locked(new_id)
            window = self.window
        if self.wire.major == 2:
            # No route asks OpenCode 2's window to show another session: it closes
            # and opens again on the new one, a close of the host's own.
            self._let_go(sid, lost_id, given_up, hold_given_up)
            move = getattr(window, "move", None)
            if move is not None:
                move(new_id)
        elif lost_id is not None:
            self.endpoint.lost(lost_id, "moved")
        noted = self._end_create()
        self._ready_event("clear", new_id, on_raised=lambda: self.endpoint.command_settled(
            request.id, Ran(new_id)))
        self._follow_noted(noted)

    def _select(self, http: Http, new_id: str) -> str | None:
        """Ask a window to show `new_id`: None once the server took the ask, or with no
        window; else why the window was not moved."""
        if self.window is None:
            return None
        try:
            code, answer = http.request("POST", self.wire.select_session,
                                        self.wire.select_body(new_id))
        except (Unreachable, NoAnswer) as exc:
            return (f"the OpenCode window was not asked to show the new session {new_id} "
                    f"({exc}); it stays on the old one")
        if 200 <= code < 300:
            return None
        detail = str(answer or "").strip()[:300] or "(no body)"
        return (f"the OpenCode window was not moved to the new session {new_id} (the "
                f"server answered {code}: {detail}); it stays on the old one")

    def _end_create(self) -> list[str]:
        """The host's own create is over: the sessions noted meanwhile."""
        with self._lock:
            noted, self._created_noted = self._created_noted or [], None
            self._changed.notify_all()
            return [n for n in noted if n not in self._own_sessions]

    def _follow_noted(self, noted: Sequence[str]) -> None:
        """Follow, in order, the window's new sessions noted during a create."""
        for child in noted:
            with self._lock:
                if self.window is None or child == self.session_id:
                    continue
                lost_id = self._follow_locked(child)
            if lost_id is not None:
                self.endpoint.lost(lost_id, "moved")
            self._ready_event("clear", child)

    def _compact(self, request: CommandRequest) -> None:
        """Post `summarize` into an idle session; settle every road but the one where
        the server took it, whose `session.compacted` Ready settles it."""
        with self._lock:
            sid, http, ready = self.session_id, self.http, self._ready
        if not ready or http is None or not sid:
            self.endpoint.command_settled(request.id, Refused("loading"))
            return
        if self.wire.major == 2:
            self._compact_2(request, http, sid)
            return
        model = self._model(http, sid)
        if model is None:
            self.endpoint.command_settled(request.id, Failed("no model known yet"))
            return
        if self.endpoint.command_entering(request.id) is not None:
            return
        try:
            status, body = http.json("GET", self.wire.status)
        except (Unreachable, NoAnswer) as exc:
            log.warning("the session's status could not be read before /compact: %s", exc)
            self.endpoint.command_settled(request.id, Refused("loading"))
            return
        with self._lock:
            busy = self._turn_id is not None or self._busy
        if busy or not self.wire.idle(status, body, sid):
            self.endpoint.command_settled(request.id, Refused("busy-turn"))
            return
        provider, model_id = model
        try:
            code, answer = http.request("POST", self.wire.summarize(sid),
                                        self.wire.summarize_body(provider, model_id),
                                        timeout=SUMMARIZE_WAIT)
        except Unreachable as exc:
            log.warning("/compact found no server: %s", exc)
            self.endpoint.command_settled(request.id, Refused("loading"))
            return
        except NoAnswer as exc:
            # The server may be compacting: its `session.compacted` settles the command,
            # or the core's bound does.
            log.warning("/compact had no answer: %s", exc)
            return
        if 200 <= code < 300 and not _json_or_empty(answer):
            # The web app's page: the server has no such route.
            log.warning("the OpenCode server answered summarize %s with a page, not "
                        "JSON (no such route); /compact refuses unsupported", code)
            self.endpoint.command_settled(request.id, Refused("unsupported"))
            return
        if 200 <= code < 300:
            return
        if code == 404 and _not_found_error(answer):
            detail = str(answer or "").strip()[:300]
            self.endpoint.command_settled(request.id, Failed(
                f"the OpenCode server refused with 404 ({MEANINGS[404]}): {detail}"))
            self._fatal(404, detail)
            return
        if code == 404:
            log.warning("the OpenCode server has no summarize route (404); /compact "
                        "refuses unsupported")
            self.endpoint.command_settled(request.id, Refused("unsupported"))
            return
        detail = str(answer or "").strip()[:300] or "(no body)"
        self.endpoint.command_settled(
            request.id, Failed(f"the OpenCode server answered {code}: {detail}"))

    def _compact_2(self, request: CommandRequest, http: Http, sid: str) -> None:
        """OpenCode 2's compaction: `POST /api/session/ID/compact {}` into an idle
        session, which needs no model. `session.compaction.ended` raises
        `Ready(compact)`, which settles it in the core; `.failed` settles it failed with
        OpenCode's words. The supervisor settles it if the server exits."""
        if self.endpoint.command_entering(request.id) is not None:
            return
        try:
            status, body = http.json("GET", self.wire.status)
        except (Unreachable, NoAnswer) as exc:
            log.warning("the session's status could not be read before /compact: %s", exc)
            self.endpoint.command_settled(request.id, Refused("loading"))
            return
        with self._lock:
            busy = self._turn_id is not None or self._busy or self._post is not None
            if not busy and self.wire.idle(status, body, sid) and sid == self.session_id:
                self._compacting = (request.id, sid)
            else:
                busy = True
        if busy:
            self.endpoint.command_settled(request.id, Refused("busy-turn"))
            return
        try:
            code, answer = http.request("POST", self.wire.compact(sid),
                                        self.wire.compact_body)
        except Unreachable as exc:
            log.warning("/compact found no server: %s", exc)
            self._compact_over(request.id)
            self.endpoint.command_settled(request.id, Refused("loading"))
            return
        except NoAnswer as exc:
            # The server may have taken it. The command waits for a compaction event,
            # server loss, or the core's bound.
            log.warning("/compact had no answer: %s", exc)
            return
        if 200 <= code < 300:
            return
        self._compact_over(request.id)
        detail = str(answer or "").strip()[:300] or "(no body)"
        if code == 404 and _not_found_error(answer):
            self.endpoint.command_settled(request.id, Failed(
                f"the OpenCode server refused with 404 ({MEANINGS[404]}): {detail}"))
            self._fatal(404, detail)
            return
        self.endpoint.command_settled(
            request.id, Failed(f"the OpenCode server answered {code}: {detail}"))

    def _compact_over(self, request_id: str) -> None:
        """The compaction `request_id` asked for is no longer awaited."""
        with self._lock:
            if self._compacting is not None and self._compacting[0] == request_id:
                self._compacting = None

    def _model(self, http: Http, sid: str) -> tuple[str, str] | None:
        """The model to compact with: the session's last assistant message's, else the
        launch's `model` option."""
        try:
            status, messages = http.json("GET", self.wire.messages(sid))
        except (Unreachable, NoAnswer) as exc:
            log.warning("the session's messages could not be read for /compact: %s", exc)
            messages = None
        else:
            if status != 200:
                messages = None
        for message in reversed(messages if isinstance(messages, list) else []):
            info = (message or {}).get("info") if isinstance(message, dict) else None
            if isinstance(info, dict) and info.get("role") == "assistant":
                found = model_of(info)
                if found is not None:
                    return found
        return model_option(self.options)

    def on_expired(self, delivery_id: str) -> None:
        with self._lock:
            given_up = False
            post = self._post
            if post is not None and post.delivery.id == delivery_id:
                self._post = None
                given_up = True
            self._changed.notify_all()
        if given_up and self.wire.major == 2:
            # Let go of its id only once it is out of the inbox.
            if post.sid:
                self._give_up(post.sid, post, None)
            threading.Thread(target=self._sweep_quietly, daemon=True,
                             name="turns-opencode-sweep").start()

    def _wait(self) -> None:
        with self._lock:
            self._changed.wait(WAIT_STEP)

    def _prompted(self, d: Delivery, start: str | None = None) -> str:
        """`d`'s text with the start context `start` and the `prompt` listeners' context
        before it, each separated by a blank line."""
        context = self.endpoint.prompt(d.text, None, delivery_id=d.id, opens=True,
                                       answer_loan=True)
        return "\n\n".join(part for part in (start, context, d.text) if part)

    def _submit(self, d: Delivery) -> None:
        """Post `d` once the host is ready and the session idle; settle it on every
        road (the adapter's duty, `harness.py`). The first delivery posted carries the
        start context; one that ends unposted leaves it for the next, and so does the
        old-code line its prompt answer took."""
        while True:
            if self._stop.is_set():
                self.endpoint.on_refused(d.id, "gone")
                return
            if not self.endpoint.is_waiting(d.id):
                return
            with self._lock:
                if self._ready_listeners_done:
                    start, self._start_context = self._start_context, None
                    break
                self._changed.wait(WAIT_STEP)
        posted = False
        loan = None
        try:
            text = self._prompted(d, start)
            loan = self.endpoint.detach_wake_loan()
            posted = self._submit_text(d, text)
        finally:
            if start is not None and not posted:
                with self._lock:
                    if self._start_context is None:
                        self._start_context = start
            if loan is not None:
                if posted:
                    self.endpoint.accept_wake_loan(loan)
                else:
                    # Its wake items stay taken, as before this line was owed.
                    self.endpoint.restore_wake_loan(replace(loan, wake=None))

    def _submit_text(self, d: Delivery, text: str) -> bool:
        """`_submit`'s loop; whether `d` was posted. On OpenCode 2 every post of `d`
        carries the one id `kept` holds."""
        kept: dict = {}
        taken: list = []
        posted = False
        try:
            posted = self._submit_loop(d, text, kept, taken)
        finally:
            if taken and not posted:
                with self._lock:
                    self._text_due = _joined(*taken, self._text_due)
        return posted

    def _submit_loop(self, d: Delivery, text: str, kept: dict, taken: list) -> bool:
        """`_submit_text`'s loop. On OpenCode 2, before the first post of `d`, the text
        at a clear or a compaction goes in front of its text (`_take_texts`), and
        `taken` keeps it for the next delivery when `d` isn't posted."""
        while True:
            if self._stop.is_set():
                self.endpoint.on_refused(d.id, "gone")
                return False
            if not self.endpoint.is_waiting(d.id):
                return False            # expired or settled elsewhere
            with self._lock:
                ready = self._ready and self.http is not None
            if not ready:
                self._wait()
                continue
            reason = self.endpoint.entering(d.id)
            if reason is None and (d.refuse_agents or d.refuse_draft):
                live = self.live()
                if d.refuse_agents and (live.agents is None or live.agents):
                    reason = "busy-agents"
                elif d.refuse_draft and live.draft:
                    reason = "draft"
            if reason is not None:
                if reason != EXPIRED:
                    self.endpoint.on_refused(d.id, reason)
                return False
            if self.wire.major == 2 and kept.get("post") is None:
                extra = self._take_texts()
                if extra:
                    taken.append(extra)
                    text = _joined(extra, text)
            outcome = self._post_once(d, text, kept)
            if outcome == "posted":
                return True
            if outcome == "busy" and d.only_if_idle:
                self.endpoint.on_refused(d.id, "busy-turn")
                return False
            if outcome == "retry":
                self._stop.wait(FLUSH_RETRY)
            else:
                self._wait()

    def _post_once(self, d: Delivery, text: str, kept: dict | None = None) -> str:
        """One status read and post: "posted" (the stream or the reconcile settles it),
        "busy", "offline" or "retry" (nothing was admitted), or "refused" (settled).
        On OpenCode 2 `kept` holds the delivery's id over every call: a 5xx is "don't
        know", as no answer is, and a 429 took nothing, so both keep it; a new id comes
        only after a 409, once the old one is shown in neither the inbox nor the messages
        of the session it was posted to."""
        kept = {} if kept is None else kept
        two = self.wire.major == 2
        sid, http = self.session_id, self.http
        try:
            status, body = http.json("GET", self.wire.status)
        except (Unreachable, NoAnswer) as exc:
            log.warning("the session's status could not be read before a post: %s", exc)
            return "offline"
        if not self.wire.idle(status, body, sid):
            return "busy"
        old = kept.get("post")
        if two and old is not None and kept.get("conflict"):
            where = self._found_2(http, old.sid, old.mid, old.at)
            inbox = self._inbox_ids(http, old.sid) if where is False else None
            if where is not False or inbox is None or old.mid in inbox:
                return "retry"          # the old id isn't shown gone yet
            kept.clear()
            old = None
        if two and old is not None and old.sid == sid:
            mid, at = old.mid, old.at
        else:
            mid, at = self.wire.mint_id(), time.time() * 1000
        post = _Post(d, mid, text, sid=sid, at=at)
        with self._lock:
            if self._turn_id is not None or self._busy:
                return "busy"
            if self.session_id != sid:
                return "offline"        # moved meanwhile: the next look posts there
            if two and self._created_noted is not None:
                # The host's own clear runs: its new session exists first, and mail
                # goes there.
                return "offline"
            if two and self._blocked_locked(sid):
                # An item given up may still wait there, and a post would start it.
                self._reconcile_wanted = True
                return "offline"
            self._post = post
            post.sending = two
        if two:
            kept["post"] = post
        try:
            code, answer = http.request("POST", self.wire.prompt(sid),
                                        self.wire.prompt_body(mid, text))
        except Unreachable as exc:
            post.sending = False
            self._unpost(post)
            log.warning("a post found no server: %s", exc)
            return "offline"
        except NoAnswer as exc:
            with self._lock:
                post.uncertain = True
                self._reconcile_wanted = True
            log.warning("post %s had no answer (%s); the session's messages will say "
                        "whether it was admitted", mid, exc)
            self._after_post(post)
            return "posted"
        if 200 <= code < 300:
            self._after_post(post)
            return "posted"
        if two and code >= 500:
            with self._lock:
                post.uncertain = True
                post.answer = f"{code}: {str(answer or '').strip()[:200] or '(no body)'}"
                self._reconcile_wanted = True
            log.warning("post %s answered %s; the session's messages and its inbox will "
                        "say whether it was taken in", mid, code)
            self._after_post(post)
            return "posted"
        post.sending = False
        self._unpost(post)
        if code >= 500 or code == 429 or (code == 409 and two):
            if code == 409:
                kept["conflict"] = True
            log.warning("post %s answered %s; trying again", mid, code)
            return "retry"
        self.endpoint.on_refused(d.id, "unsupported")     # the server turned the post down
        self._fatal(code, answer)
        return "refused"

    def _unpost(self, post: _Post) -> None:
        with self._lock:
            if self._post is post:
                self._post = None

    def window_closed(self, status: int | None) -> None:
        """The person closed the window: the session ends."""
        self.endpoint.on_gone(f"the OpenCode window closed with status {status or 0}")

    def window_failed(self, reason: str) -> None:
        """The window could not open: the session ends with the reason."""
        log.error("%s", reason)
        self.endpoint.on_gone(reason)

    def _fatal(self, code: int, detail) -> None:
        """A refusal a retry cannot fix: the endpoint ends with the server's answer."""
        meaning = MEANINGS.get(code, "a refusal a retry cannot fix")
        detail_text = str(detail or "").strip()[:300] or "(no body)"
        reason = (f"the OpenCode server refused with {code} ({meaning}): {detail_text}")
        self.trouble = reason
        log.error("%s", reason)
        threading.Thread(target=self.endpoint.on_gone, args=(reason,), daemon=True,
                         name="turns-opencode-gone").start()


def _work_dir_of(session) -> str | None:
    """The folder a session record names (OpenCode 2's `location.directory`), or None."""
    location = session.get("location") if isinstance(session, dict) else None
    work_dir = location.get("directory") if isinstance(location, dict) else None
    return work_dir if isinstance(work_dir, str) and work_dir else None


def _created(message: dict) -> float:
    """When an OpenCode 2 message was created, in ms; never older than anything when it
    doesn't say."""
    when = message.get("time")
    created = when.get("created") if isinstance(when, dict) else None
    return created if isinstance(created, (int, float)) else float("inf")


def _guards_state(plugins) -> str | None:
    """turns' guards in OpenCode 2's plugin list: "active", the words of a failure, or
    None while the list doesn't name them yet."""
    from .opencode_plugin import PLUGIN_FILE, PLUGIN_ID

    for plugin in plugins if isinstance(plugins, list) else ():
        if not isinstance(plugin, dict):
            continue
        source = plugin.get("source") if isinstance(plugin.get("source"), dict) else {}
        path = str(source.get("path") or "").replace("\\", "/")
        if plugin.get("id") != PLUGIN_ID and not path.endswith(f"/{PLUGIN_FILE}"):
            continue
        state = plugin.get("state") if isinstance(plugin.get("state"), dict) else {}
        if state.get("status") == "active":
            return "active"
        if state.get("status") == "failed":
            return str(state.get("error") or "failed")
    return None


def _json_or_empty(raw) -> bool:
    """Whether an answer's body is JSON, or empty: anything else is a page."""
    text = str(raw or "").strip()
    if not text:
        return True
    try:
        json.loads(text)
    except ValueError:
        return False
    return True


def _not_found_error(raw) -> bool:
    """Whether a body is OpenCode's own `NotFoundError`, the answer for a missing
    session (a missing route answers otherwise)."""
    try:
        body = json.loads(str(raw or ""))
    except ValueError:
        return False
    return isinstance(body, dict) and body.get("name") == "NotFoundError"


def _brief(info: dict) -> dict:
    return {"id": info.get("id"), "finish": info.get("finish"), "error": info.get("error")}


def _log_line(line: str) -> None:
    log.debug("server: %s", line.rstrip())


_HOSTS: list[tuple[Endpoint, OpenCodeHarness]] = []
_HOSTS_LOCK = threading.Lock()


def launch(cwd, *, instructions: str | None = None,
           instruction_files: Sequence[str] = (), env=None, options=None,
           additions=None, resume: str | None = None, fork: str | None = None,
           window: bool = False, asks: str | None = None):
    """Launch a hosted OpenCode session (experimental) and return its live turns
    ``Session``. Returns once the server listens, the session exists and its event
    stream is reconciled; raises with the reason when any of that fails.

    ``additions`` is the launch's ``LaunchAdditions`` for ``opencode``; without it the
    host asks ``launch_additions`` once itself, and with it asks nothing. Its variables
    go over ``env`` and its options (a ``permission`` fragment among them) under
    ``options``, a mapping in both joined.

    ``instruction_files`` names OpenCode instruction paths that follow turns' own
    instructions file in the server config. ``resume`` names a session to load instead
    of creating one; ``fork`` names one to
    fork, and the session is the new copy. ``asks`` (`ASK_ANSWERS`) answers every
    permission ask of the session and its children that way and rejects their
    questions; None leaves them to a client. ``window`` opens ``opencode attach`` on the
    session in this process's terminal (`opencode_host.OpenCodeWindow`), and the session
    ends when the person closes it; it needs a controlling terminal.

    The host runs inside the calling process until that process ends. The entry
    ``moxi-turns-opencode-host`` runs it as a process of its own; ``launch_args`` turns
    that entry's flags into this call's keywords."""
    return _launch(cwd, instructions=instructions, instruction_files=instruction_files,
                   env=env, options=options,
                   additions=additions, resume=resume, fork=fork, window=window,
                   asks=asks)[0]


def _launch(cwd, *, instructions=None, instruction_files=(), env=None, options=None,
            additions=None, resume=None, fork=None, window=False, asks=None,
            opened: list | None = None):
    """`launch`, returning the endpoint beside the session, for the host entry.

    With `opened`, the endpoint is appended to it as soon as it is open. A stop asked
    (an exception that is not an ``Exception``) once the session is up then leaves the
    endpoint up, for the caller to end as it ends any stop."""
    from .additions import for_host

    path = Path(cwd).resolve()
    if not path.is_dir():
        raise FileNotFoundError(f"OpenCode working directory does not exist: {path}")
    env, options = for_host("opencode", additions, cwd=path, env=env, options=options)
    harness = OpenCodeHarness(path, instructions=instructions,
                              instruction_files=instruction_files, env=env, options=options,
                              resume=resume, fork=fork, asks=asks, watched=window)
    opener = None
    if window:
        from .opencode_host import OpenCodeWindow

        opener = OpenCodeWindow(harness)
    session = _run(harness, window=opener, opened=opened)
    return session, harness.endpoint


def _run(harness: OpenCodeHarness, *, window=None, opened: list | None = None):
    endpoint = Endpoint(harness, env=harness.env).open()
    if opened is not None:
        opened.append(endpoint)
    try:
        harness.start()
        session = turns_client.find(session_id=harness.session_id)
        if session is None:
            raise RuntimeError("the OpenCode endpoint opened but could not be found")
        if window is not None:
            harness.window = window.start()
    except BaseException as exc:
        if (opened is not None and harness.started.is_set()
                and not isinstance(exc, Exception)):
            raise
        endpoint.stop("the OpenCode launch failed")
        raise
    with _HOSTS_LOCK:
        _HOSTS.append((endpoint, harness))
    return session


def launch_args(argv) -> dict:
    """The keywords of `launch` (``cwd``, ``options``, ``instructions``,
    ``instruction_files``, ``resume``, ``fork``, ``window``, ``asks``) from the flags
    of ``moxi-turns-opencode-host``. A bad flag raises
    ``moxi_turns.codex_host.UsageError``, a ``ValueError``."""
    from .opencode_host import launch_args as parse

    return parse(argv)


_UNREAD = object()


def _binary_row(binary: str, *, text=_UNREAD, major=_UNREAD) -> moxi_doctor.Row:
    """The binary row: ok for an OpenCode 1.x or 2.x, the host's two wires, saying when a
    2.x is newer than the newest turns was tried on; a fail for any other major and for
    a version that can't be read, with the host's own refusal."""
    name = "OpenCode binary (experimental host)"
    words = "Install OpenCode 2, a version turns can run sessions with"
    if text is _UNREAD:
        text = version_text(binary)
    if major is _UNREAD:
        major = major_version(text)
    number = version_number(text)
    if major in (1, 2) and number is not None:
        detail = f"{binary}, OpenCode {text}"
        if major == 2 and _newer(number, NEWEST_TRIED):
            detail += (f"; newer than {NEWEST_TRIED}, the newest OpenCode 2 turns was "
                       f"tried on")
        return moxi_doctor.Row(MODULE, name, "ok", detail)
    if number is not None:
        said = unknown_major_words(number)
        problem = "Turns runs sessions on OpenCode 1.x and 2.x only"
    else:
        said = unreadable_words(binary, text)
        problem = ("OpenCode did not report a version turns can read, so turns does not "
                   "run sessions with it")
    return moxi_doctor.Row(MODULE, name, "fail", said, problem=problem, fix_words=words,
                           fix_command=_OPENCODE_INSTALL_2)


def _newer(number: str, than: str) -> bool:
    def key(text: str) -> tuple:
        return tuple(int(part) for part in text.split("."))

    return key(number) > key(than)


def rows() -> list[moxi_doctor.Row]:
    """OpenCode's doctor rows: the host's binary, experimental and optional, so no binary
    is `off`; when installed, its version (`version_text`) is ok on 1.x and 2.x and fails
    on any other major or when it can't be read (`_binary_row`); and turns' guards plugin
    in the user's plugin folder (`opencode_plugin.row`)."""
    from .opencode_plugin import row

    binary = resolve_binary()
    if not binary:
        return [moxi_doctor.Row(
            MODULE, "OpenCode binary (experimental host)", "off",
            "opencode is not on PATH or in the installer's directory"), row()]
    text = version_text(binary)
    major = major_version(text)
    return [_binary_row(binary, text=text, major=major), row()]


def _close_hosts() -> None:
    with _HOSTS_LOCK:
        hosts = list(_HOSTS)
        _HOSTS.clear()
    for endpoint, _ in hosts:
        endpoint.stop("the launching process ended")


atexit.register(_close_hosts)

__all__ = [
    "agent_model_2",
    "config_content",
    "database_of",
    "launch",
    "launch_args",
    "launch_config",
]
