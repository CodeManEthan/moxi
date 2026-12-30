"""The stop mark: the latch a session's stop fires, and turns' guard that holds a stopped
session to wrap-up.

A launch with a stop mark stamps `MOXI_USAGE_STOP_AT`, the mark (a multiple `<k>x`,
`moxi_usage.thresholds.cost_multiple`). A self-relaunch stop stamps
`MOXI_USAGE_STOP_HANDOFFS`, the launch's handoff folder. A queue stop stamps
`MOXI_USAGE_STOP_WAY_OUT=queue` and `MOXI_USAGE_STOP_HANDOFF`, its exact run hand-off
file; that file's parent is its sole hand-off root. Either may stamp
`MOXI_USAGE_STOP_ROOT`, the one round folder its run may also write its notes in.
usage's warn-at listener (`moxi_usage.mark`) measures the main session
against the mark's threshold, and the first reading at or above it fires the stop: it
writes the latch, `STATE/usage/stop/<harness>-<session_id>.json`, and adds one line for
the model, the stop text. For a model the table can't price the threshold is an estimate
(`moxi_usage.estimates`), never capped by an assumed window; the latch then keeps what it
rested on under `ESTIMATE_KEY`, and the stop text and every refusal after it add the
sentence that says so (`estimate_sentence`), without its half on how the real numbers get
in once the table prices the model. A latch without that key latched at an exact mark. A fired stop never re-arms: a compaction that shrinks the context
leaves it latched, the endpoint's `gone` leaves the file in place, so a resume of the same
session stays stopped, and only the doctor's `marks` sweep removes it, after
`marks.max_age_days`.

**The guard** `usage.stop` covers every tool call of the main loop on Claude, Codex and
OpenCode, and runs only in a session whose launch stamped a stop mark (`on_for`), so it costs
nothing on any other. Before judging each call it reads what the session's record gained
since the last
call. A request at the hard mark, or a compaction after the warn mark, writes the latch;
the after-tool listener remains a second writer. On OpenCode the compaction is sessions'
`compaction` marker (an assistant message by the `compaction` agent or with `summary`
true), measured at the newest request before it. sessions' forward read of OpenCode's
database hands a whole message on again whenever one of its rows changes, so the guard
takes each tool call, finished request and marker of it once (`Rereads`).

**The commit switch.** A launch that also stamps `MOXI_USAGE_STOP_AT_COMMIT=1` latches at
its first commit after its stop mark (the warn mark). The record is read first: where it
shows the hard mark or a compaction past the warn mark, the run latches and no git is
started. Else the guard reads the worktree's `HEAD` before the call runs (`read_head`:
`git rev-parse` in the call's folder, ended `HEAD_READ_S` after the check began) and
keeps it by the call's id (`CommitWatch`). The crossing
request is the first request the record shows at or past the warn mark, its threshold
read at that request. Each git directory's baseline is its first `HEAD` read before a
call made by that request or a later one, so a call in another repository doesn't hide
the worktree. The first call that finds `HEAD` moved from its git directory's baseline
latches. So a commit made by a call of the crossing request latches at the next call,
whether the guard reads that request at that call or one call later, and the calls of one
request share one baseline. Any git directory latches, not only the worktree's: a commit
in another repository between two of the run's calls there latches, whoever made it. A
`HEAD` that can't be read latches nothing and leaves the reads and baselines as they are;
the next call reads it again. The reads and the baselines are also kept in
`STATE/usage/stop/<harness>-<session_id>.heads`, so they hold from one process to the
next; the sweep that deletes the latches deletes it. The file names the stop mark its
baselines were fixed at: a run with another mark, such as a session resumed with a higher
one, starts with none and fixes its own once it is past its mark.

With no latch it allows. Latched, it allows only:

* what the allowlist (`moxi_usage.allowlist`) allows with the run's hand-in roots
  (`hand_in_roots`: the mode's hand-off root, `handoff_roots`, and the stamped round
  folder when it is an existing absolute folder) and no work root: git's wrap-up forms in the session's
  working directory, `Write`, `Edit` and bounded `Read` of `.md` files under a root,
  Codex's `apply_patch` of such files, and the mode's commands (`COMMANDS`, or
  `QUEUE_COMMANDS` for a queue stop) and those `stop.allow_commands` lists (default none), where `<handoff>` is a path under a root
  by the hand-off rule and `<work-paths>` one or more paths under the folder the command
  runs in;
* comms' MCP tools (server `comms`, `mcp__comms__<tool>` on Claude and in Codex's
  hooks alike, and on OpenCode `comms_<tool>` for comms' tools `COMMS_VERBS`, the name
  OpenCode gives an MCP server's tool), and on the shell `moxi comms <verb> ...` for the
  message verbs `COMMS_VERBS`, written bare or as the exact command comms stamped for the
  session (`MOXI_COMMS_COMMAND`, read from the session's own environment, never from
  the command; its name from comms' API, so with no comms only the bare form passes),
  one command passing the allowlist's lexer;
* a words file for `moxi comms send --message-file`: `Write` of a `.json` file under a
  hand-in root, and Codex's `apply_patch` adding one there (no `Edit` of one, no other
  type, nothing in the project's own folders); and a new `.json` file, written the same
  ways, directly in the folder comms names for the session's message files
  (`message_file_dir`), where nothing else may be written or read. A refused file write's
  reason says where one may go;
* the tools `WRAP_UP_TOOLS` (Claude's; Codex has neither): `Skill`, so a handoff skill
  can be loaded, and `ToolSearch`, so comms' MCP tools can be loaded where Claude Code
  holds them back. Neither acts on its
  own: a tool `ToolSearch` loads is judged by this guard when it is called. A skill acts
  on its own when it runs forked in a subagent (`context: fork` in its frontmatter), and
  a subagent's calls are not this guard's, so `Skill` is allowed only for a skill that
  runs inline (`skill_refusal`): one whose file is found where Claude Code finds skills
  and none of whose files forks. A skill with no file found (Claude Code's own bundled
  skills, a managed or `--add-dir` one) can't be told, and is refused.

Everything else is refused with the mode's words, the estimate's sentence where the latch
keeps one, and the allowlist's reason in brackets.
Self-relaunch keeps `stop.deny_text`, its `{mark}` and `{folder}` filled in. Queue mode
tells the model to return for a new queue run and omits self-relaunch from its command
allowlist. A subagent's calls are not the guard's: the stop
measures the main context, which only the main loop's calls grow.

With no round folder stamped and no commands listed, the allowance is the mode's
hand-off root and its commands alone.

**The hand-in a caller reads.** `hand_in` reads a run's record for its hand-in steps,
the calls this guard would let it make once stopped, judged by the same allowlist with
the run's own roots and commands, so a waiter outside the run can tell whether it is
still handing in. It reads Claude's, Codex's and OpenCode's records (`SEEN_HARNESSES`); an
OpenCode call runs in the folder its assistant message names (`path.cwd`). `stop_state` says whether a run has passed its stop mark: latched, or
a request at or past its notice mark (`MOXI_USAGE_WARN_AT`) in its record, the mark read
as the notice reads it, an estimate included.

**What raises.** A judge that can't check a call raises, and None means it looked. The
judge raises (`Unchecked`, or the error a read met) when the session's record can't be
found or read; when the stop mark can't be worked out at the newest request (the model
has no price, or a row of the model table doesn't read; a mark that is an estimate is
worked out), and with the commit switch the warn mark too; once a compaction comes whose
warn mark can't be worked out, until the session latches; when the latch is there and
can't be read and the record doesn't show the stop itself; and on any other error of its
own. A session already latched is refused before its record is read, so a record that is
gone costs no refusal; and while usage's config can't be read the refusal keeps the
shipped words. A session with no stop mark, one not past it and a record that holds no
request yet are no fault. Each fault is logged once per kind and process. The guard's
`on_error` is `allow`, so turns lets the call run; the guard is named in `LOG_ONLY_BREAKS`,
so the agent reads nothing of it, and the reason goes to turns' log and `moxi doctor
turns`. A latch that can't be read is still no latch to `latched`, which
the warn-at listener reads too.

Importing this module imports nothing beyond `_thread`, `os` and usage's `mark`; the core
and the allowlist load at the first call that needs them.
"""

from __future__ import annotations

import _thread
import os

from .mark import (QUEUE_STOP_WAY_OUT, STOP_AT_ENV, STOP_HANDOFF_ENV, STOP_HANDOFFS_ENV,
                   STOP_WAY_OUT_ENV, safe_id, stop_selected)

#: The launcher's stamp of the one round folder a stopped run may also write notes in.
STOP_ROOT_ENV = "MOXI_USAGE_STOP_ROOT"
#: The launcher's stamp of the commit switch: `SWITCH_ON` latches a marked run at its
#: first commit after its stop mark.
STOP_AT_COMMIT_ENV = "MOXI_USAGE_STOP_AT_COMMIT"
SWITCH_ON = "1"
#: The seconds from the start of the stop's check in which a git asked for `HEAD` answers
#: or is ended: less than the check's own time, which ending git and the rest need too.
HEAD_READ_S = 0.4

#: The guard's id and its name in usage's `GUARDS`.
GUARD_ID = "usage.stop"
NAME = "stop"
#: The setting that holds the refusal's words, and the one that lists more commands.
DENY_TEXT_KEY = "stop.deny_text"
ALLOW_COMMANDS_KEY = "stop.allow_commands"
#: The latches' directory under usage's state directory, and a latch's schema.
STATE_DIR = "stop"
SCHEMA = 1
#: The latch's key for what an estimated mark rested on.
ESTIMATE_KEY = "estimate"
#: What the commit switch keeps for the next process ends in this, its schema, and the
#: most `HEAD` reads it holds.
HEADS_SUFFIX = ".heads"
HEADS_SCHEMA = 1
HEADS_KEPT = 64
#: The prefix of comms' MCP tools in a Claude session (`mcp__<server>__<tool>`).
COMMS_TOOL_PREFIX = "mcp__comms__"
#: The tools a stopped session may call: they load a skill or a tool's schema and act on
#: nothing themselves. `Skill` only for a skill that runs inline (`skill_refusal`).
SKILL_TOOL = "Skill"
WRAP_UP_TOOLS = (SKILL_TOOL, "ToolSearch")
#: A skill's frontmatter key, and its value that runs the skill forked in a subagent.
CONTEXT_KEY, FORK = "context", "fork"
#: The comms verbs a stopped session may run on the shell: its message verbs, which are
#: also comms' MCP tools.
COMMS_VERBS = ("send", "reply", "agents", "whoami", "history", "remove")
#: comms' MCP tools as OpenCode names them: `<server>_<tool>`.
OPENCODE_COMMS_TOOLS = tuple(f"comms_{verb}" for verb in COMMS_VERBS)
#: The harness whose forward read hands a message on again (`Rereads`).
OPENCODE = "opencode"
#: The commands a stopped session may run, as the allowlist's word lists.
COMMANDS = (
    ("moxi", "launcher", "handoff", "dir"),
    ("moxi", "launcher", "relaunch", "--self", "--handoff", "<handoff>"),
    ("moxi", "repo", "rules"),
)
#: The commands a queue-stopped session may run. The queue owns the next run, so it has
#: no self-relaunch command and already knows the exact hand-off file.
QUEUE_COMMANDS = (("moxi", "repo", "rules"),)
#: Stop purposes stamped by the launcher.
QUEUE, RELAUNCH = QUEUE_STOP_WAY_OUT, "relaunch"
#: What the stop text names as the handoff folder when the launch stamped none.
NO_HANDOFF_DIR = "the folder `moxi launcher handoff dir` names"
#: The logger a problem goes to.
LOGGER = "moxi.usage"


# --- the latch --------------------------------------------------------------------------

def state_dir(env=None):
    """`STATE/usage/stop`."""
    from moxi.paths import Layout

    return Layout("usage").state_dir(env) / STATE_DIR


def latch_file(harness: str, session_id: str, env=None):
    """The session's latch, or None when the id can't name a file."""
    from .harnesses import SESSIONS

    if harness not in SESSIONS or not safe_id(session_id):
        return None
    return state_dir(env) / f"{harness}-{session_id}.json"


def heads_file(harness: str, session_id: str, env=None):
    """Where the session's commit switch keeps its reads, beside its latch, or None when
    the id can't name a file."""
    path = latch_file(harness, session_id, env)
    return None if path is None else path.with_name(f"{harness}-{session_id}{HEADS_SUFFIX}")


def read_latch(path) -> dict | None:
    """A latch as a dict, or None when it is missing or not one."""
    import json

    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        return None
    return doc


_latched: dict[tuple[str, str], dict] = {}
_lock = _thread.allocate_lock()


class _RecordReader:
    """The forward read of one marked run's record."""

    __slots__ = ("source", "cursor", "fold", "open_ids", "context_window", "provider",
                 "commits", "rereads", "lock", "unworked", "unjudged")

    def __init__(self, harness: str | None = None):
        from .thresholds import Fold

        self.source = None
        self.cursor: str | None = None
        self.fold = Fold()
        self.open_ids: set[str] = set()
        self.context_window: int | None = None
        self.provider: str | None = None
        self.commits: CommitWatch | None = None
        self.rereads = Rereads(harness)
        self.lock = _thread.allocate_lock()
        #: Why a mark the newest request needs can't be worked out, else None.
        self.unworked: str | None = None
        #: Why a compaction's warn mark couldn't be worked out, kept until the run latches.
        self.unjudged: str | None = None


class Rereads:
    """What a forward read of an OpenCode record has already taken.

    sessions' OpenCode cursor hands a whole message on again whenever any of its rows is
    new or changed, so one tool call, finished request or compaction marker can come in
    several batches. `again(record)` is True for one this reader already took, and takes
    it otherwise: a tool call by its call id, a finished request by its id, a marker by
    its message. An open request is never taken, so its finished reading comes through.
    On every other harness `again` is always False."""

    __slots__ = ("on", "taken")

    def __init__(self, harness: str | None):
        self.on = harness == OPENCODE
        self.taken: set[tuple] = set()

    def again(self, record) -> bool:
        if not self.on:
            return False
        kind = getattr(record, "kind", None)
        if kind == "tool_call":
            key = (kind, getattr(record, "call_id", None))
        elif kind == "request" and getattr(record, "final", None) is not False:
            key = (kind, getattr(record, "request_id", None))
        elif kind == "marker":
            at = getattr(record, "at", None)
            key = (kind, getattr(record, "marker", None),
                   at.get("id") if isinstance(at, dict) else None)
        else:
            return False
        if key[-1] is None:
            return False
        if key in self.taken:
            return True
        self.taken.add(key)
        return False

    def clear(self) -> None:
        self.taken.clear()


_record_readers: dict[tuple[str, str], _RecordReader] = {}


def latched(harness: str, session_id: str, env=None) -> dict | None:
    """The session's latch, or None when it has none: held in memory once found, else one
    `stat` of its file. A file that is there and can't be read is no latch here (logged
    once); the guard's `decide` raises for it unless the record shows the stop."""
    key = (harness, session_id)
    with _lock:
        found = _latched.get(key)
    if found is not None:
        return found
    path = latch_file(harness, session_id, env)
    if path is None:
        return None
    try:
        os.stat(path)
    except OSError:
        return None
    found = read_latch(path)
    if found is None:
        _warn("latch", f"the stop latch {path} can't be read")
        return None
    with _lock:
        _latched[key] = found
    return found


def latch(harness: str, session_id: str, *, mark: str, tokens: int, threshold: int,
          model: str | None, at: float, purpose: str = RELAUNCH, env=None,
          estimate: dict | None = None) -> bool:
    """Write the session's latch unless a readable one is there; True only for the call
    that wrote it. The latch is held in memory either way. `estimate` is what an
    estimated mark rested on (`moxi_usage.estimates.record`), kept under `estimate`; a
    latch without that key latched at an exact mark."""
    path = latch_file(harness, session_id, env)
    if path is None:
        return False
    import json

    from moxi.files import update

    body = {"schema": SCHEMA, "harness": harness, "session_id": session_id, "mark": mark,
            "tokens": tokens, "threshold": threshold, "model": model, "fired_at": at,
            "purpose": purpose if purpose in (QUEUE, RELAUNCH) else RELAUNCH}
    if estimate is not None:
        body[ESTIMATE_KEY] = dict(estimate)
    made: list[bool] = []

    def create(old: bytes | None) -> bytes:
        if old is not None:
            try:
                doc = json.loads(old)
            except ValueError:
                doc = None
            if isinstance(doc, dict) and doc.get("schema") == SCHEMA:
                body.clear()
                body.update(doc)
                return old
        made.append(True)
        return (json.dumps(body, indent=1, sort_keys=True) + "\n").encode("utf-8")

    update(path, create)
    with _lock:
        _latched[(harness, session_id)] = dict(body)
    return bool(made)


def sweep(*, now: float, max_age_days: float, env=None) -> tuple[int, list[str]]:
    """Delete the latches (and their lock files) last changed more than `max_age_days`
    days before `now`. Never raises: returns how many latches went and what could not be
    deleted."""
    root = state_dir(env)
    try:
        names = os.listdir(root)
    except FileNotFoundError:
        return 0, []
    except OSError as exc:
        return 0, [f"{root}: {exc}"]
    oldest = now - max_age_days * 86400.0
    swept, problems = 0, []
    for name in names:
        path = os.path.join(root, name)
        try:
            if os.lstat(path).st_mtime < oldest:
                os.remove(path)
                swept += name.endswith(".json")
        except FileNotFoundError:
            continue
        except OSError as exc:
            problems.append(f"{path}: {exc}")
    return swept, problems


def reset() -> None:
    """Forget the latches held in memory and the cached text (tests)."""
    with _lock:
        _latched.clear()
        _record_readers.clear()
    _text_cache[:] = [None, None]
    _said.clear()


# --- the stop text ----------------------------------------------------------------------

_text_cache: list = [None, None]


def _settings(env=None) -> tuple[str, tuple[tuple[str, ...], ...]]:
    """(`stop.deny_text`, `stop.allow_commands`) now, read again only when usage's config
    file changes; the shipped defaults when the config can't be read (logged once). An
    entry of the commands that is not a list of words is left out."""
    from moxi.paths import Layout

    path = Layout("usage").config_file(env)
    try:
        st = os.stat(path)
        key = (str(path), st.st_size, st.st_mtime_ns, st.st_ino)
    except OSError:
        key = (str(path), None)
    if _text_cache[0] != key:
        from .settings import current, schema

        try:
            settings = current(env)
            text, listed = settings[DENY_TEXT_KEY], settings[ALLOW_COMMANDS_KEY]
        except Exception:  # noqa: BLE001 - an unreadable config keeps the shipped words
            _warn("config", "usage's config could not be read; the stop uses its shipped "
                            "words", exc_info=True)
            keys = schema().keys
            text, listed = keys[DENY_TEXT_KEY].default, keys[ALLOW_COMMANDS_KEY].default
        commands = tuple(tuple(c) for c in listed if isinstance(c, list) and c
                         and all(isinstance(w, str) and w and not w.isspace() for w in c))
        _text_cache[:] = [key, (text, commands)]
    return _text_cache[1]


def deny_text(env=None) -> str:
    """`stop.deny_text` now (`_settings`)."""
    return _settings(env)[0]


def commands(env=None, session_env=None) -> tuple[tuple[str, ...], ...]:
    """The commands a stopped session with the stamps `session_env` may run: its mode's
    (`QUEUE_COMMANDS` for a queue stop, else `COMMANDS`), then `stop.allow_commands`."""
    queue = session_env is not None and way_out(session_env) == QUEUE
    return (QUEUE_COMMANDS if queue else COMMANDS) + _settings(env)[1]


def hand_in_roots(session_env) -> tuple[str, ...]:
    """The folders a stopped session may write its `.md` notes in: its mode's hand-off
    root (`handoff_roots`), and the stamped round folder when it is an existing absolute
    folder."""
    roots = list(handoff_roots(session_env))
    root = session_env.get(STOP_ROOT_ENV)
    if isinstance(root, str) and os.path.isabs(root) and os.path.isdir(root):
        roots.append(root)
    return tuple(roots)


def stop_text(session_env, env=None) -> str:
    """The stop text for a session with the stamps `session_env`: `stop.deny_text` with
    the mark and the handoff folder filled in."""
    mark = session_env.get(STOP_AT_ENV) or "unknown"
    if way_out(session_env) == QUEUE:
        handoff = session_env.get(STOP_HANDOFF_ENV) or "the queue run's hand-off file"
        return (f"This queue run is past its stop mark ({mark}). Only wrap-up works now: "
                "finish allowed wrap-up, commit when the slice rule permits it, write "
                f"the queue hand-off at {handoff}, send what you owe on comms, then "
                "return. The queue starts a fresh run for work that remains.")
    return fill(deny_text(env), mark=mark,
                handoff_dir=session_env.get(STOP_HANDOFFS_ENV) or NO_HANDOFF_DIR)


def estimate_sentence(held) -> str:
    """For a latch `held` at an estimated mark, a space and the sentence that says what
    the mark rested on (`moxi_usage.estimates.sentence_of`); else nothing."""
    kept = held.get(ESTIMATE_KEY) if isinstance(held, dict) else None
    if kept is None:
        return ""
    from .estimates import sentence_of

    said = sentence_of(kept)
    return f" {said}" if said else ""


def way_out(session_env) -> str:
    """The stop's purpose: `queue` only when stamped, else the existing `relaunch`."""
    return QUEUE if session_env.get(STOP_WAY_OUT_ENV) == QUEUE else RELAUNCH


def handoff_roots(session_env) -> tuple[str, ...]:
    """The stop mode's sole hand-off root, or none when its stamp cannot name one."""
    if way_out(session_env) == QUEUE:
        handoff = session_env.get(STOP_HANDOFF_ENV)
        if isinstance(handoff, str) and os.path.isabs(handoff) and handoff.endswith(".md"):
            return (os.path.dirname(handoff),)
        return ()
    handoff_dir = session_env.get(STOP_HANDOFFS_ENV)
    return (handoff_dir,) if isinstance(handoff_dir, str) and os.path.isabs(handoff_dir) else ()


def fill(text: str, *, mark: str, handoff_dir: str) -> str:
    """`text` with `{mark}` and `{folder}` (`handoff_dir`) filled in; text whose braces
    don't read as those is given as written."""
    try:
        return text.format_map({"mark": mark, "folder": handoff_dir})
    except (KeyError, ValueError, IndexError, AttributeError):
        return text


# --- the guard --------------------------------------------------------------------------

def on_for(env) -> bool:
    """turns' `sessions` function: whether the guard runs in a session started with
    `env`. True when the launch stamped a stop mark."""
    return bool(env.get(STOP_AT_ENV))


def load_first(call) -> None:
    """Import what `judge` imports as it judges `call`, for a process that judges one call
    and ends (turns' `LOADS_FIRST`). It reads no record, setting or price; a session with
    no stop mark loads nothing."""
    env = getattr(call, "env", None)
    if env and env.get(STOP_AT_ENV):
        load_reading(call, ("Source", "find", "records_since"), commits=has_commit_switch(env))


def load_reading(call, names: tuple[str, ...], *, commits: bool) -> None:
    """Import what a judge of `call` needs to read its record and answer: `names` of
    sessions' API, the harness's reader, usage's own modules and turns, and with `commits`
    what `read_head` needs."""
    from moxi import files, modules, paths, place, writes  # noqa: F401 -- loaded early
    from moxi_sessions import api as sessions

    from . import (allowlist, ceiling, context, estimates, models,  # noqa: F401 -- loaded early
                   settings, thresholds)

    # sessions' API imports each reader at the first use of its name.
    harness = getattr(call, "harness", None)
    for name in (*names, harness or "Source"):
        getattr(sessions, name, None)
    modules.load("turns")
    if harness == OPENCODE:
        import sqlite3  # noqa: F401 -- loaded early
    if commits:
        from moxi import git, proc  # noqa: F401 -- loaded early

        # The core imports psutil at the first call that needs it.
        proc.identity(os.getpid())


def judge(call):
    """turns' judge for `usage.stop`: None, or turns' `Deny(reason)`. Raises what `decide`
    raises, logged once per kind."""
    from .ceiling import Unchecked

    try:
        reason = decide(call)
    except Unchecked:
        raise                                # logged where it was found
    except Exception:
        _warn("judge", "the stop could not check a call", exc_info=True)
        raise
    if reason is None:
        return None
    from moxi import modules

    return modules.load("turns").api.Deny(reason)


def decide(call, *, env=None) -> str | None:
    """The refusal for `call`, or None to let it run, as `judge` gives it. `env` locates
    usage's state and config, the process's when None. Raises `Unchecked`, or the error a
    read met, when it can't check the call (the module's "What raises")."""
    if getattr(call, "agent_id", None):
        return None
    harness, session_id = getattr(call, "harness", None), getattr(call, "session_id", None)
    if not isinstance(harness, str) or not isinstance(session_id, str):
        return None
    held = latched(harness, session_id, env)
    if held is None:
        unread = _unread_latch(harness, session_id, env)
        session_env = getattr(call, "env", None)
        from collections.abc import Mapping

        session_env = session_env if isinstance(session_env, Mapping) else {}
        hard_mark = stop_selected(session_env)
        if hard_mark is not None:
            cause = _read_cause(call, hard_mark, session_env, env)
            if cause is not None:
                mark_name, tokens, threshold, model, at, kept = cause
                _latch_kept(harness, session_id, mark=mark_name, tokens=tokens,
                            threshold=threshold, model=model, at=at,
                            purpose=way_out(session_env), env=env, estimate=kept)
                held = latched(harness, session_id, env)
        if held is None and unread is not None:
            raise _unchecked("latch", unread)
    if held is None:
        return None
    tool = getattr(call, "tool", None)
    from collections.abc import Mapping

    session_env = getattr(call, "env", None)
    session_env = session_env if isinstance(session_env, Mapping) else {}
    if harness == OPENCODE:
        if tool in OPENCODE_COMMS_TOOLS:
            return None
    else:
        if tool == SKILL_TOOL:
            why = skill_refusal(getattr(call, "input", None), getattr(call, "cwd", None),
                                session_env)
            if why is None:
                return None
            return f"{stop_text(session_env, env)}{estimate_sentence(held)} ({why})"
        if isinstance(tool, str) and (tool.startswith(COMMS_TOOL_PREFIX)
                                      or tool in WRAP_UP_TOOLS):
            return None
    home = session_env.get("HOME")
    from .allowlist import allowed, view

    tool, tool_input = view(harness, tool, getattr(call, "input", None))
    ok, why = allowed(tool, tool_input, getattr(call, "cwd", None),
                      handoff_roots=hand_in_roots(session_env), work_roots=(),
                      commands=commands(env, session_env), home=home, words_files=True,
                      words_dir=words_dir(session_env))
    if ok:
        return None
    if tool == "Bash" and isinstance(tool_input, Mapping) and comms_verb(
            tool_input.get("command"), home, comms_command(session_env)):
        return None
    text = stop_text(session_env, env) + estimate_sentence(held)
    return f"{text} ({why})" if why else text


def _unread_latch(harness: str, session_id: str, env) -> str | None:
    """Why the session's latch is there and can't be read, else None (none is there, or
    the id names no file)."""
    path = latch_file(harness, session_id, env)
    if path is None:
        return None
    try:
        os.stat(path)
    except FileNotFoundError:
        return None
    except OSError as exc:
        return f"the stop latch {path} can't be read: {exc.strerror or exc}"
    if read_latch(path) is None:
        return f"the stop latch {path} is there and can't be read"
    return None


def _latch_kept(harness: str, session_id: str, **fields) -> None:
    """`latch`, held in memory when the file can't be written (logged once): the stop
    the record shows stands either way."""
    try:
        latch(harness, session_id, **fields)
    except Exception:  # noqa: BLE001 - a latch not written leaves the stop as it is
        _warn("latch-write", "the stop could not write a latch; the stop stands",
              exc_info=True)
        body = {"schema": SCHEMA, "harness": harness, "session_id": session_id,
                "mark": fields["mark"], "tokens": fields["tokens"],
                "threshold": fields["threshold"], "model": fields["model"],
                "fired_at": fields["at"], "purpose": fields["purpose"]}
        if fields.get("estimate") is not None:
            body[ESTIMATE_KEY] = dict(fields["estimate"])
        with _lock:
            _latched[(harness, session_id)] = body


def _unchecked(kind: str, why: str):
    """`why` as the error a judge raises, logged once per kind."""
    from .ceiling import Unchecked

    _warn(kind, f"the stop could not check a call: {why}")
    return Unchecked(why)


def _kept(point, provider) -> dict | None:
    """What `point`'s mark rested on when it is an estimate (`estimates.record`)."""
    if point.estimate is None or point.estimate.words is None:
        return None
    from .estimates import record

    return record(point, provider)


def _read_cause(call, hard_mark: str, session_env, env) -> tuple | None:
    """The first hard request or post-warn compaction in the record gained by `call`, as
    `(mark, tokens, threshold, model, at, estimate)`, `estimate` what an estimated mark
    rested on (`moxi_usage.estimates.record`) or None."""
    import time

    head_by = time.monotonic() + HEAD_READ_S
    harness = call.harness
    session_id = call.session_id
    key = (harness, session_id)
    with _lock:
        reader = _record_readers.get(key)
        if reader is None:
            reader = _record_readers[key] = _RecordReader(harness)
    with reader.lock:
        return _read_cause_locked(reader, call, hard_mark, session_env, env, head_by)


def _read_cause_locked(reader: _RecordReader, call, hard_mark: str, session_env, env,
                       head_by: float) -> tuple | None:
    """`_read_cause` with the run's reader held, `HEAD` read by the monotonic time
    `head_by`. Raises `Unchecked` when the record can't be found or a mark it needs can't
    be worked out (the module's "What raises")."""
    import time

    from .mark import selected

    warn_mark = selected(session_env)[0]
    watch, head, cause = None, None, None
    if warn_mark is not None and has_commit_switch(session_env):
        watch = reader.commits = reader.commits or CommitWatch(
            heads_file(call.harness, call.session_id, env))
        watch.start(warn_mark)
    try:
        cause = _record_cause(reader, call, hard_mark, warn_mark, watch, env)
    finally:
        # A record that couldn't be read may show this call later, so its read is kept.
        if watch is not None and cause is None:
            head = read_head(getattr(call, "cwd", None), head_by - time.monotonic())
            watch.before_call(getattr(call, "tool_use_id", None), head)
    if cause is None and watch is not None and watch.record_head(head, head_by):
        tokens, limit, model, kept = watch.crossing
        cause = (warn_mark, tokens, limit, model, time.time(), kept)
    if cause is None:
        why = reader.unworked or reader.unjudged
        if why is not None:
            raise _unchecked("mark", why)
    return cause


def _record_cause(reader: _RecordReader, call, hard_mark: str, warn_mark: str | None,
                  watch: CommitWatch | None, env) -> tuple | None:
    """`_read_cause`'s answer from the record alone, `watch` told of the calls and
    requests it gained."""
    source = _record_source(reader, call)
    from moxi_sessions import api as sessions

    from . import thresholds
    from .mark import bound_thresholds, carried_request

    kinds = ("marker", "request") + (("tool_call",) if watch is not None else ())
    batch = sessions.records_since(source, reader.cursor, kinds=kinds)
    # One table for the whole batch: a price or window that changes counts at the next call.
    table = _table(env) if batch.records else None
    if batch.reset:
        reader.cursor = None
        reader.fold = thresholds.Fold()
        reader.open_ids.clear()
        reader.context_window = reader.provider = None
        reader.rereads.clear()
        reader.unworked = reader.unjudged = None
        if watch is not None:
            watch.restart()
    cause = None
    for record in batch.records:
        if reader.rereads.again(record):
            continue
        if record.kind == "tool_call":
            if watch is not None and record.agent_id is None:
                watch.call(record.call_id)
            continue
        if record.kind == "request":
            if record.sidechain is True:
                continue
            if record.synthetic is True or carried_request(record):
                if watch is not None:
                    watch.request(None)
                continue
            request_id = record.request_id
            final = record.final is not False
            if request_id in reader.open_ids:
                if final:
                    reader.open_ids.discard(request_id)
                if watch is not None:
                    watch.request(None)
                continue
            folded = thresholds.call_of(record)
            if folded is None or (folded.cache_read is None and not final):
                if folded is None and final:
                    reader.unworked = "the session's newest request does not say its input " \
                                      "tokens"
                if watch is not None and final:
                    watch.request(None)
                continue
            reader.fold.add(folded)
            if not final:
                reader.open_ids.add(request_id)
            _record_facts(reader, record)
            point = thresholds.point(reader.fold, marks=(hard_mark,), table=table, env=env)
            bound_thresholds(point, hard_mark=hard_mark,
                             reported_window=reader.context_window,
                             provider=reader.provider, env=env, table=table)
            limit = point.marks[hard_mark].tokens
            reader.unworked = None if limit is not None else _unworked(point, hard_mark)
            if cause is None and limit is not None and folded.context >= limit:
                cause = (hard_mark, folded.context, limit, point.model,
                         _record_time(record), _kept(point, reader.provider))
            if watch is not None and not watch.crossed:
                warn = thresholds.point(reader.fold, marks=(warn_mark,), table=table, env=env)
                bound_thresholds(warn, hard_mark=None,
                                 reported_window=reader.context_window,
                                 provider=reader.provider, env=env, table=table)
                warn_limit = warn.marks[warn_mark].tokens
                if warn_limit is None and reader.unworked is None:
                    reader.unworked = _unworked(warn, warn_mark)
                crossed = warn_limit is not None and folded.context >= warn_limit
                watch.request((folded.context, warn_limit, warn.model,
                               _kept(warn, reader.provider)) if crossed else None)
            continue
        if record.kind == "marker" and record.marker == "compaction" and warn_mark:
            point = thresholds.point(reader.fold, marks=(warn_mark,), table=table, env=env)
            bound_thresholds(point, hard_mark=None, reported_window=reader.context_window,
                             provider=reader.provider, env=env, table=table)
            limit = point.marks[warn_mark].tokens
            before = getattr(record, "pre_tokens", None)
            if not _positive_int(before):
                before = reader.fold.last_context or None
            if cause is None and limit is not None and before is not None and before >= limit:
                cause = (warn_mark, before, limit, point.model, _record_time(record),
                         _kept(point, reader.provider))
            elif limit is None and before is not None and reader.fold.calls:
                reader.unjudged = reader.unjudged or _unworked(point, warn_mark)
    for request_id in batch.closed:
        reader.open_ids.discard(request_id)
    reader.cursor = batch.cursor
    return cause


def _table(env):
    """The model table in effect, or None while usage's config can't be read: each point
    then asks for it and says why it has no mark."""
    from moxi.config import ConfigError

    from .models import table

    try:
        return table(env)
    except ConfigError:
        return None


def _unworked(point, mark_name: str) -> str:
    """Why `point`'s mark `mark_name` has no tokens."""
    return (f"the {mark_name} mark for {point.model or 'an unnamed model'} can't be worked "
            f"out: {point.marks[mark_name].reason}")

# --- the commit switch ------------------------------------------------------------------

def has_commit_switch(session_env) -> bool:
    """Whether the launch stamped the commit switch on."""
    return session_env.get(STOP_AT_COMMIT_ENV) == SWITCH_ON


def read_head(cwd, timeout_s: float | None = None) -> tuple[str, str] | None:
    """(git directory, commit) of the worktree the absolute folder `cwd` is in, from `git
    rev-parse --absolute-git-dir HEAD` run there by the core's `moxi.git.run`, ended at
    once at `timeout_s` (`HEAD_READ_S` when None); None when it can't be read, whatever
    the reason, and with no time left no git is started. The folder decides the
    repository, not a `GIT_DIR` in this process's environment."""
    timeout_s = HEAD_READ_S if timeout_s is None else timeout_s
    if not isinstance(cwd, str) or not os.path.isabs(cwd) or timeout_s <= 0:
        return None
    from moxi import git

    try:
        answer = git.run(cwd, "rev-parse", "--absolute-git-dir", "HEAD",
                         timeout_s=timeout_s, grace_s=0)
    except (OSError, ValueError):                         # a NUL in `cwd`
        return None
    lines = answer.text.splitlines() if answer.ok else []
    if len(lines) != 2 or not lines[0]:
        return None
    commit = lines[1].strip().lower()
    if len(commit) not in (40, 64) or any(c not in "0123456789abcdef" for c in commit):
        return None
    return lines[0], commit


class CommitWatch:
    """The commit switch's reading of one run.

    The record's tool calls (`call`) wait for the request that made them (`request`): a
    call comes before its request in both Claude's and Codex's records. `before_call`
    keeps the `HEAD` read before each call by the call's id, unless the record has just
    shown that call's request to be under the mark. A request with a `crossing`
    (context, threshold, model and, for the stop guard, what an estimated mark rested on)
    at or past the stop mark is the crossing request; until
    then the reads of the calls each request made are dropped. `record_head` fixes one
    baseline per git directory: the first read in that directory before a call of the
    crossing request or a later one, else the first read there it is given. It answers
    whether the current read is a different commit from its git directory's baseline. A
    `HEAD` that isn't known (None) is not kept and fixes, moves and drops nothing.

    With a `path` the reads, and once fixed the baselines and the crossing, are also kept
    in that file, which a new watch starts from. A process writes it at its first call
    before the baselines are fixed, when it fixes them, and at a git directory's first
    read after that; else it goes on in memory. Each write is made under the file's lock
    and before the call it judges runs, so of two processes at once the later one finds
    the other's read, and what the file holds stands. `make` is called before a write to
    make the file's folder. A file that can't be read or doesn't hold what it should
    counts as none, and one that can't be written leaves the watch in memory (each logged
    once), as does a lock another process holds: the wait for it takes at most half of the
    time left until `by`, the monotonic time a write's caller gives (`HEAD_READ_S` from now
    when None).

    `start` names the run's warn mark, which the file names too, and takes what the file
    holds. `latch` keeps there what a run was latched with at a commit (`latched`), for a
    run whose own latch another process couldn't find. Baselines, a crossing and a latch
    made at another warn mark count as none."""

    __slots__ = ("heads", "pending", "dropped", "crossed", "crossing", "after",
                 "baselines", "path", "make", "known", "kept", "mark", "latched", "found")

    def __init__(self, path=None, make=None, mark: str | None = None):
        self.heads: dict[str, tuple[str, str]] = {}
        self.pending: list[str] = []
        #: The calls under the mark the record showed since the last `before_call`.
        self.dropped: set[str] = set()
        self.crossed = False
        self.crossing: tuple | None = None
        self.after: list[str] = []
        #: git directory -> its baseline commit; None until the crossing's calls show.
        self.baselines: dict[str, str] | None = None
        self.path, self.make = path, make
        #: The calls whose reads the file held when this watch last read or wrote it.
        self.known: set[str] = set()
        #: Whether this watch has written the file, or tried to.
        self.kept = False
        #: The run's warn mark; None until `start`.
        self.mark: str | None = None
        #: What the run was latched with at a commit made at `mark`, else None.
        self.latched: dict | None = None
        #: What the file held when this watch was made, until `start` takes it.
        self.found = None if path is None else self._load()
        if mark is not None:
            self.start(mark)

    def start(self, mark: str) -> None:
        """Judge by the warn mark `mark`, with what the file holds of it."""
        if mark == self.mark:
            return
        if self.mark is not None:
            self.baselines = self.latched = None
            self.restart()
        self.mark = mark
        found, self.found = self.found, None
        self._merge(found)

    def before_call(self, call_id, head: tuple[str, str] | None) -> None:
        """Keep the read made before the call `call_id` (the first known, if judged
        twice)."""
        if (head is not None and self.baselines is None and isinstance(call_id, str)
                and call_id and call_id not in self.dropped):
            self.heads.setdefault(call_id, head)
        self.dropped.clear()

    def call(self, call_id) -> None:
        """A tool call the record shows."""
        if self.baselines is not None or not isinstance(call_id, str) or not call_id:
            return
        (self.after if self.crossed else self.pending).append(call_id)

    def request(self, crossing: tuple | None) -> None:
        """A request the record shows, made by the calls shown since the last one."""
        if self.crossed:
            return
        if crossing is not None:
            self.crossed, self.crossing = True, crossing
            self.after = self.pending + self.after
        else:
            for call_id in self.pending:
                self.heads.pop(call_id, None)
            self.dropped.update(self.pending)
        self.pending = []

    def restart(self) -> None:
        """The record is read again from its start: what it showed is forgotten, and
        baselines already fixed are kept."""
        if self.baselines is None:
            self.pending, self.after = [], []
            self.crossed, self.crossing = False, None

    def record_head(self, head: tuple[str, str] | None, by: float | None = None) -> bool:
        """Take `head`, the read before this call, fixing the baselines when the
        crossing's calls first show and a git directory's baseline at its first read;
        return whether `head` is a commit past its git directory's baseline. For None it
        does nothing."""
        if head is None:
            return False
        if self.path is not None and self._has_news(head):
            self._keep(lambda: self._settle(head), by)
        else:
            self._settle(head)
        if self.baselines is None:
            return False
        git_dir, commit = head
        return self.baselines[git_dir] != commit

    def latch(self, held: dict, by: float | None = None) -> None:
        """Keep `held`, what the run is latched with at a commit; the first kept stands."""
        def take() -> None:
            self.latched = self.latched or held

        if self.path is not None:
            self._keep(take, by)
        else:
            take()

    def _settle(self, head: tuple[str, str]) -> None:
        """Fix what the reads so far fix (`record_head`)."""
        if self.baselines is None:
            if not self.crossed or not self.after:
                return
            self.baselines = {}
            for call_id in self.after:
                read = self.heads.get(call_id)
                if read is not None:
                    self.baselines.setdefault(read[0], read[1])
            self.heads.clear()
            self.after = []
        self.baselines.setdefault(head[0], head[1])

    def _has_news(self, head: tuple[str, str]) -> bool:
        """Whether the next process needs more than the file holds."""
        if self.baselines is not None:
            return head[0] not in self.baselines
        if self.crossed and self.after:
            return True
        return not self.kept and bool(self.known or self.heads)

    def _keep(self, settle, by: float | None) -> None:
        """Call `settle` with what the file holds taken, and write the outcome there."""
        import time

        settled = []

        def write(old: bytes | None) -> bytes:
            self._merge(None if old is None else self._parsed(old))
            settle()
            settled.append(True)
            return self._bytes()

        self.kept = True
        try:
            from moxi.files import atomic_write, lock

            if self.make is not None:
                self.make()
            left = HEAD_READ_S if by is None else by - time.monotonic()
            with lock(f"{self.path}.lock", timeout_s=max(0.0, left / 2)):
                try:
                    with open(self.path, "rb") as fh:
                        old = fh.read()
                except FileNotFoundError:
                    old = None
                atomic_write(self.path, write(old))
        except Exception:  # noqa: BLE001 - what the next process misses, this one judges by
            _warn("heads-write", f"the commit switch could not write {self.path}; it goes "
                                 "on in memory", exc_info=True)
        if not settled:
            settle()

    def _load(self) -> dict | None:
        """The file's content, or None when there is none to go by."""
        try:
            with open(self.path, "rb") as fh:
                return self._parsed(fh.read())
        except FileNotFoundError:
            return None
        except OSError as exc:
            _warn("heads", f"the commit switch can't read {self.path}: {exc}")
            return None

    def _parsed(self, raw: bytes) -> dict | None:
        found = _heads_doc(raw)
        if found is None:
            _warn("heads", f"{self.path} doesn't hold the commit switch's reads; it starts "
                           "again from this call")
        return found

    def _merge(self, found: dict | None) -> None:
        """Take what the file holds over what this watch does, but for the reads this
        watch has dropped since it last met them there."""
        if found is None:
            return
        if found["baselines"] is not None and found["mark"] == self.mark:
            self.baselines = {**(self.baselines or {}), **found["baselines"]}
            self.crossed, self.crossing = True, found["crossing"]
            self.latched = found["latched"] or self.latched
            self.heads.clear()
            self.pending, self.after = [], []
            return
        for call_id, head in found["heads"].items():
            if call_id not in self.known:
                self.known.add(call_id)
                self.heads[call_id] = head

    def _bytes(self) -> bytes:
        import json

        heads = dict(list(self.heads.items())[-HEADS_KEPT:])
        self.known = set(heads)
        body = {"schema": HEADS_SCHEMA, "mark": self.mark, "heads": heads,
                "baselines": self.baselines,
                "crossing": None if self.baselines is None else self.crossing,
                "latched": self.latched}
        return (json.dumps(body) + "\n").encode("utf-8")


def _heads_doc(raw: bytes) -> dict | None:
    """The commit switch's file as `mark`, `heads`, `baselines`, `crossing` and `latched`,
    or None when it isn't one."""
    import json

    try:
        doc = json.loads(raw)
        if doc["schema"] != HEADS_SCHEMA:
            return None
        heads = {call_id: (git_dir, commit)
                 for call_id, (git_dir, commit) in doc["heads"].items()}
        mark, latched = doc["mark"], doc["latched"]
        if not (isinstance(mark, str) and isinstance(latched, dict | None)):
            return None
        baselines, crossing = doc["baselines"], None
        if baselines is not None:
            baselines = dict(baselines)
            tokens, threshold, model, estimate = (*doc["crossing"], None)[:4]
            if not (_positive_int(tokens) and _positive_int(threshold)
                    and isinstance(model, str | None) and isinstance(estimate, dict | None)):
                return None
            crossing = (tokens, threshold, model, estimate)
        words = [word for head in heads.values() for word in head]
        words += [] if baselines is None else baselines.values()
    except (AttributeError, KeyError, RecursionError, TypeError, ValueError):
        return None
    if not all(isinstance(word, str) for word in words):
        return None
    return {"mark": mark, "heads": heads, "baselines": baselines, "crossing": crossing,
            "latched": latched}


def _record_source(reader: _RecordReader, call):
    """The run's record: the call's `record_path`, else the session found by its id.
    Raises `Unchecked` when no record of the session is found."""
    if reader.source is not None:
        return reader.source
    path = getattr(call, "record_path", None)
    if isinstance(path, str) and path:
        from moxi_sessions.api import Source

        reader.source = Source(call.harness, path, call.session_id)
        return reader.source
    from moxi_sessions import api as sessions

    from .context import _source

    found, _held_by, why = _source(sessions, call.session_id, call.harness)
    if found is None:
        raise _unchecked("record", why)
    reader.source = found
    return found


def _record_facts(reader: _RecordReader, record) -> None:
    window = getattr(record, "context_window", None)
    if _positive_int(window):
        reader.context_window = window
    provider = getattr(record, "provider", None)
    if isinstance(provider, str) and provider:
        reader.provider = provider


def _positive_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _record_time(record) -> float:
    value = getattr(record, "time", None)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    import time

    return time.time()


def comms_verb(command: object, home: str | None = None, stamped: str | None = None) -> bool:
    """Whether `command` is one of comms' message verbs `COMMS_VERBS` on the shell, with
    no `cd <dir> &&` and no second command: `moxi comms <verb> ...` written bare and
    passing the allowlist's lexer, or `stamped`, the exact command comms stamped for the
    session (its `MOXI_COMMS_COMMAND`, in the shell's own form: `/path/moxi comms`,
    `'/a b/moxi' comms`, `& 'C:\\...\\moxi.exe' comms`), compared as text, then
    `<verb> ...` passing the lexer. Any other path to a `moxi` is refused."""
    from .allowlist import AND, Refused, lex

    if not isinstance(command, str):
        return False
    if not isinstance(home, str) or not os.path.isabs(home):
        home = os.path.expanduser("~")
    prefix = stamped.strip() if isinstance(stamped, str) else ""
    if prefix and command.startswith(prefix) and command[len(prefix):][:1] in (" ", "\t"):
        return _verb_words(command[len(prefix):], home)
    try:
        words = lex(command, home)
    except Refused:
        return False
    if any(word is AND for word in words):
        return False
    return words[:2] == ["moxi", "comms"] and len(words) >= 3 and words[2] in COMMS_VERBS


def _verb_words(text: str, home: str) -> bool:
    """Whether `text` lexes as words that start with a comms message verb, with no
    `&&`."""
    from .allowlist import AND, Refused, lex

    try:
        words = lex(text, home)
    except Refused:
        return False
    return (not any(word is AND for word in words) and bool(words)
            and words[0] in COMMS_VERBS)


def comms_command(session_env) -> str | None:
    """The comms command stamped for the session with the stamps `session_env`
    (`MOXI_COMMS_COMMAND`, by the name comms' API gives it), or None: none stamped, or no
    comms here to name the variable."""
    from collections.abc import Mapping

    if not isinstance(session_env, Mapping):
        return None
    name = _comms_command_env()
    value = session_env.get(name) if name else None
    return value if isinstance(value, str) and value.strip() else None


#: The comms interface whose API names the stamped command's variable (`COMMAND_ENV`).
COMMS_INTERFACE = 2


def _comms_command_env() -> str | None:
    from moxi import modules

    found = modules.load("comms", interface=COMMS_INTERFACE)
    name = getattr(found.api, "COMMAND_ENV", None) if found.ok else None
    return name if isinstance(name, str) and name else None


def message_file_dir(session_env) -> str | None:
    """The folder the session with the environment `session_env` writes its message files
    in, as comms answers it, or None: no environment, no comms here or one that names no
    such folder, the working folder, or an answer that is no absolute path."""
    if not session_env:
        return None
    from moxi import modules

    found = modules.load("comms", interface=COMMS_INTERFACE)
    ask = getattr(found.api, "message_file_dir", None) if found.ok else None
    if not callable(ask):
        return None
    try:
        place = ask(session_env)
        place = None if place is None else os.fspath(place)
    except Exception:  # noqa: BLE001 - a comms that can't answer names no folder
        _warn("message-file-dir", "comms could not name the message-file folder; a words "
                                  "file goes under a hand-in root only", exc_info=True)
        return None
    return place if isinstance(place, str) and os.path.isabs(place) else None


def words_dir(session_env):
    """`message_file_dir` for `session_env` as the allowlist asks it: a function that asks
    comms at its first call only."""
    import functools

    return functools.cache(lambda: message_file_dir(session_env))


# --- skills -----------------------------------------------------------------------------

#: One part of a skill's name (`handoff`, either part of `plugin:skill`).
_NAME_PART = r"[A-Za-z0-9][A-Za-z0-9._-]*"
#: How many folders, the working directory first, project skills are looked for in.
PROJECT_DEPTH = 64


def skill_refusal(tool_input, cwd, session_env) -> str | None:
    """Why a `Skill` call past the stop is refused, or None when its skill runs inline:
    a file of it is found (`skill_files`) and none sets `context: fork`."""
    import re
    from collections.abc import Mapping

    name = tool_input.get("skill") if isinstance(tool_input, Mapping) else None
    name = name.strip().removeprefix("/") if isinstance(name, str) else ""
    if not re.fullmatch(rf"{_NAME_PART}(:{_NAME_PART})*", name):
        return "Skill names no skill a file can be found for"
    files = skill_files(name, cwd, session_env)
    if not files:
        return (f"no file of skill {name} is found, so whether it runs in a subagent "
                "can't be told")
    for path in files:
        forks = skill_forks(path)
        if forks is None:
            return f"skill {name}'s file {path} can't be read"
        if forks:
            return f"skill {name} runs forked in a subagent"
    return None


def skill_files(name: str, cwd, session_env) -> list[str]:
    """The files Claude Code may load for the skill `name`, each one that is there.

    A bare name is looked for under Claude's folder (`CLAUDE_CONFIG_DIR`, else
    `~/.claude`, as `session_env` places it), under `.claude` in `cwd` and each folder
    above it up to its repository's root, as `skills/<name>/SKILL.md` and the older
    `commands/<name>.md`, and among the skills Claude syncs from the account
    (`skills/synced/<bucket>/<name>/SKILL.md`). `<plugin>:<name>` is looked for only in
    each installed copy of that plugin (Claude's `plugins/installed_plugins.json`), the
    same two ways, so it never matches another skill that shares its bare name; none is
    found when the plugin isn't listed, or the name has more than one `:`."""
    from moxi.paths import claude_home

    *spaces, bare = name.split(":")
    try:
        claude_dir = str(claude_home(session_env))
    except LookupError:
        claude_dir = None
    if spaces:
        roots = _plugin_dirs(claude_dir, spaces[0]) if len(spaces) == 1 and claude_dir \
            else []
    else:
        roots = [claude_dir] if claude_dir else []
        roots += [os.path.join(d, ".claude") for d in _project_dirs(cwd)]
    found = []
    for root in roots:
        found.append(os.path.join(root, "skills", bare, "SKILL.md"))
        found.append(os.path.join(root, "commands", f"{bare}.md"))
    if claude_dir and not spaces:
        synced = os.path.join(claude_dir, "skills", "synced")
        try:
            buckets = sorted(os.listdir(synced))
        except OSError:
            buckets = []
        found += [os.path.join(synced, b, bare, "SKILL.md") for b in buckets]
    return [path for path in dict.fromkeys(found) if os.path.isfile(path)]


def _project_dirs(cwd) -> list[str]:
    """`cwd` and each folder above it, up to the first that holds `.git` (its
    repository's root) or the top of the file system."""
    if not isinstance(cwd, str) or not os.path.isabs(cwd):
        return []
    out, at = [], os.path.normpath(cwd)
    while len(out) < PROJECT_DEPTH:
        out.append(at)
        up = os.path.dirname(at)
        if os.path.exists(os.path.join(at, ".git")) or up == at:
            break
        at = up
    return out


def _plugin_dirs(claude_dir: str, plugin: str) -> list[str]:
    """The install folders of `plugin`, from any marketplace, that Claude's plugin list
    names; none when the list can't be read."""
    import json

    try:
        with open(os.path.join(claude_dir, "plugins", "installed_plugins.json"),
                  encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return []
    plugins = doc.get("plugins") if isinstance(doc, dict) else None
    out = []
    for key, copies in plugins.items() if isinstance(plugins, dict) else ():
        if str(key).split("@", 1)[0] != plugin or not isinstance(copies, list):
            continue
        out += [c["installPath"] for c in copies
                if isinstance(c, dict) and isinstance(c.get("installPath"), str)]
    return out


def skill_forks(path) -> bool | None:
    """Whether the skill file `path` runs forked in a subagent: its frontmatter (between
    a first line `---` and the next) sets `context: fork`. None when it can't be read."""
    try:
        with open(path, encoding="utf-8") as fh:
            head = fh.read(65536)
    except (OSError, UnicodeDecodeError):
        return None
    lines = head.splitlines()
    if not lines or lines[0].strip() != "---":
        return False
    for line in lines[1:]:
        if line.strip() == "---":
            break
        key, colon, value = line.partition(":")
        if colon and key.strip() == CONTEXT_KEY:
            return value.split("#", 1)[0].strip().strip("'\"").lower() == FORK
    return False


# --- the hand-in a caller reads ---------------------------------------------------------

#: rounds' default run limit for `moxi rounds check`, in seconds, for a check whose words
#: name no `--timeout-s`.
CHECK_LIMIT_S = 3600.0
#: The harnesses whose tool names the allowlist knows.
SEEN_HARNESSES = ("claude", "codex", "opencode")
#: The tools the allowlist judges, by the names Claude and Codex's hooks give them.
KNOWN_TOOLS = ("Bash", "Edit", "Read", "Write", "apply_patch")
#: Codex's shell tools as its rollouts name them; each is read as `Bash`.
CODEX_SHELLS = ("exec_command", "local_shell", "shell", "shell_command")
#: Codex's code-mode tool: its script makes calls the rollout doesn't record one by one.
CODEX_CODE_MODE = "exec"
#: The Codex lines that name the folder a turn's calls run in, as `cwd`.
CODEX_WHERE_KINDS = ("session_meta", "turn_context")
#: A hand-in step's kinds.
STEP_KINDS = ("check", "comms", "command", "commit", "git", "write")


class HandInStep:
    """One hand-in step of a run's record: `call_id`, `tool`, `kind` (one of
    `STEP_KINDS`), `started_at` (epoch seconds, None when the record gives no time),
    `ended_at` (the time of its result, None while the record holds none) and `limit_s`,
    the seconds its own words allow it (None when they name none)."""

    __slots__ = ("call_id", "tool", "kind", "started_at", "ended_at", "limit_s")

    def __init__(self, call_id: str, tool: str, kind: str, started_at: float | None,
                 ended_at: float | None, limit_s: float | None):
        self.call_id, self.tool, self.kind = call_id, tool, kind
        self.started_at, self.ended_at, self.limit_s = started_at, ended_at, limit_s

    @property
    def open(self) -> bool:
        """True while the record holds no result for it."""
        return self.ended_at is None

    def as_dict(self) -> dict:
        return {name: getattr(self, name) for name in self.__slots__}

    def __eq__(self, other: object) -> bool:
        return isinstance(other, HandInStep) and self.as_dict() == other.as_dict()

    def __repr__(self) -> str:
        return f"HandInStep({self.as_dict()!r})"


class HandIn:
    """What a run's record shows of its hand-in: `seen` (False, with `reason`, when the
    record can't tell its hand-in steps apart), `steps` in record order, `open_steps`,
    `last_end` (the latest end of a step, None for none) and `path`, the record read."""

    __slots__ = ("session_id", "harness", "seen", "steps", "reason", "path")

    def __init__(self, session_id: str, harness: str | None, *, seen: bool,
                 steps: tuple[HandInStep, ...] = (), reason: str | None = None,
                 path: str | None = None):
        self.session_id, self.harness, self.seen = session_id, harness, seen
        self.steps, self.reason, self.path = steps, reason, path

    @property
    def open_steps(self) -> tuple[HandInStep, ...]:
        return tuple(step for step in self.steps if step.open)

    @property
    def last_end(self) -> float | None:
        ends = [step.ended_at for step in self.steps if step.ended_at is not None]
        return max(ends) if ends else None

    def as_dict(self) -> dict:
        return {"session_id": self.session_id, "harness": self.harness, "seen": self.seen,
                "steps": [step.as_dict() for step in self.steps], "reason": self.reason,
                "path": self.path, "last_end": self.last_end}


class StopState:
    """Whether a run has passed its stop mark: `latched`, `past_mark` (latched, or a
    request at or past `threshold`), `mark` (the stamped notice mark, None for none),
    `context` (the newest request's, None for none), `threshold` (the mark in tokens,
    None when unknown) and `reason` when the record or the mark could not be read."""

    __slots__ = ("session_id", "harness", "latched", "past_mark", "mark", "context",
                 "threshold", "reason")

    def __init__(self, session_id: str, harness: str | None, *, latched: bool,
                 past_mark: bool, mark: str | None = None, context: int | None = None,
                 threshold: int | None = None, reason: str | None = None):
        self.session_id, self.harness = session_id, harness
        self.latched, self.past_mark, self.mark = latched, past_mark, mark
        self.context, self.threshold, self.reason = context, threshold, reason

    def as_dict(self) -> dict:
        return {name: getattr(self, name) for name in self.__slots__}


def _hand_in_source(session_id: str, harness: str, record_path, session_roots):
    """(source, path, reason): the run's record, from `record_path` when given, else
    found by id under `session_roots`."""
    from moxi_sessions import api as sessions

    if isinstance(record_path, str) and record_path:
        return sessions.Source(harness, record_path, session_id), record_path, None
    from .context import _source

    source, _held, why = _source(sessions, session_id, harness, session_roots=session_roots)
    path = getattr(source, "path", None)
    return source, str(path) if path is not None else None, why


def _cwd_of(record) -> str | None:
    """The absolute folder a record's line names as its `cwd`, else None."""
    from collections.abc import Mapping

    extra = getattr(record, "extra", None)
    found = extra.get("cwd") if isinstance(extra, Mapping) else None
    return found if isinstance(found, str) and os.path.isabs(found) else None


def _opencode_cwd(record) -> str | None:
    """The absolute folder an OpenCode assistant message names as its `path.cwd`."""
    from collections.abc import Mapping

    extra = getattr(record, "extra", None)
    path = extra.get("path") if isinstance(extra, Mapping) else None
    found = path.get("cwd") if isinstance(path, Mapping) else None
    return found if isinstance(found, str) and os.path.isabs(found) else None


def _time(value) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def _decoded(value):
    """A call's input, a JSON object written as text read as the object."""
    if isinstance(value, str) and value.lstrip().startswith("{"):
        import json

        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _shell_text(args) -> str | None:
    """The shell text of a Codex shell call's arguments."""
    from collections.abc import Mapping

    if not isinstance(args, Mapping):
        return None
    text = args.get("cmd", args.get("command"))
    if isinstance(text, str):
        return text
    if isinstance(text, list) and text and all(isinstance(w, str) for w in text):
        if len(text) == 3 and text[1] in ("-c", "-lc"):
            return text[2]
        import shlex

        return shlex.join(text)
    return None


def call_view(harness: str, name, tool_input, server=None) -> tuple[str, object] | None:
    """A recorded call as the allowlist reads it, `(tool, input)`, with `("comms", None)`
    for comms' tools; None for a name it doesn't know."""
    from collections.abc import Mapping

    if not isinstance(name, str):
        return None
    if harness == OPENCODE:
        if name in OPENCODE_COMMS_TOOLS:
            return "comms", None
        from .allowlist import view

        tool, viewed = view(harness, name, tool_input)
        return (tool, viewed) if tool in KNOWN_TOOLS else None
    if name.startswith(COMMS_TOOL_PREFIX) or server == "comms":
        return "comms", None
    if harness == "codex":
        if name == "apply_patch":
            text = tool_input.get("input") if isinstance(tool_input, Mapping) else tool_input
            return "apply_patch", {"command": text}
        if name in CODEX_SHELLS:
            args = _decoded(tool_input)
            text = _shell_text(args)
            if text is None:
                return "Bash", {}
            view = {"command": text}
            workdir = args.get("workdir", args.get("working_directory"))
            if isinstance(workdir, str) and workdir:
                view["workdir"] = workdir
            return "Bash", view
    if name in KNOWN_TOOLS:
        return name, tool_input
    return None


def _duration(word: str) -> float | None:
    """The seconds a `timeout` duration names (`170`, `2.5m`, `1h`, `1d`)."""
    import re

    found = re.fullmatch(r"(\d+(?:\.\d+)?)([smhd]?)", word)
    if found is None:
        return None
    scale = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}[found.group(2)]
    seconds = float(found.group(1)) * scale
    return seconds if seconds > 0 else None


#: `timeout`'s options that take a value as the next word.
_TIMEOUT_VALUED = ("-k", "-s", "--kill-after", "--signal")


def timeout_limit(words) -> float | None:
    """The seconds the first `timeout` among `words` allows its command, None when no
    `timeout` names a duration."""
    for k, word in enumerate(words):
        if word != "timeout":
            continue
        rest, j = words[k + 1:], 0
        while j < len(rest) and isinstance(rest[j], str) and rest[j].startswith("-"):
            j += 2 if rest[j] in _TIMEOUT_VALUED else 1
        return _duration(rest[j]) if j < len(rest) and isinstance(rest[j], str) else None
    return None


def check_limit(words) -> float | None:
    """For words that run `moxi rounds check`, the seconds its `--timeout-s` names, else
    `CHECK_LIMIT_S`; None for any other command."""
    words = [w for w in words if isinstance(w, str)]
    at = next((k for k in range(len(words) - 2)
               if words[k:k + 3] == ["moxi", "rounds", "check"]), None)
    if at is None:
        return None
    for k, word in enumerate(words[at + 3:], start=at + 3):
        value = None
        if word == "--timeout-s" and k + 1 < len(words):
            value = words[k + 1]
        elif word.startswith("--timeout-s="):
            value = word.partition("=")[2]
        if value is not None:
            try:
                seconds = float(value)
            except ValueError:
                return CHECK_LIMIT_S
            return seconds if seconds > 0 else CHECK_LIMIT_S
    return CHECK_LIMIT_S


def _step_kind(tool: str, tool_input, cwd, roots, listed, home,
               stamped: str | None = None, ask_dir=None, *,
               completed_write: bool = False) -> tuple[str, float | None] | None:
    """(kind, limit) of a call the stop would let a stopped run make; None for one it
    would refuse and for a `Read`. `stamped` is the run's stamped comms command, `ask_dir`
    its `words_dir`. A recorded result that succeeded can count a new words file even
    if the file is still there. A call outside the hand-in roots needs that result:
    the wrapper can pick a different place from the one in the launch record."""
    from collections.abc import Mapping

    if tool == "comms":
        return "comms", None
    if tool == "Read":
        return None
    if tool == "Bash" and isinstance(tool_input, Mapping) and comms_verb(
            tool_input.get("command"), home, stamped):
        return "comms", None
    from .allowlist import AND, allowed, lex

    ok, _why = allowed(tool, tool_input, cwd, handoff_roots=roots, work_roots=(),
                       commands=listed, home=home, words_files=True,
                       words_dir=ask_dir if completed_write else None,
                       recorded=completed_write)
    if not ok:
        return None
    if tool != "Bash":
        return "write", None
    words = lex(tool_input["command"], home or os.path.expanduser("~"))
    if AND in words:
        words = words[words.index(AND) + 1:]
    limit = check_limit(words)
    if limit is not None:
        return "check", limit
    if words[:1] == ["git"]:
        return ("commit" if "commit" in words else "git"), None
    return "command", timeout_limit(words)


def hand_in(session_id: str, *, harness: str, stamps=None, cwd: str | None = None,
            record_path: str | None = None, env=None, session_roots=None) -> HandIn:
    """The hand-in steps the run's record shows (`HandIn`). `stamps` are the run's launch
    stamps (its hand-in roots and its home); `cwd` the folder its commands run in, else each
    call's own where the record gives one (a Claude line's `cwd`; on Codex the newest
    `session_meta` or `turn_context` line's before the call); `record_path` its record,
    else found by id.

    The record reads as can't see when it holds no tool calls, none the allowlist knows by
    name, a Codex code-mode `exec` call, or a known call (other than comms') with no folder
    to run in."""
    from collections.abc import Mapping

    stamps = stamps if isinstance(stamps, Mapping) else {}
    if harness not in SEEN_HARNESSES:
        return HandIn(session_id, harness, seen=False,
                      reason=f"usage can't tell {harness}'s tool calls apart")
    source, path, why = _hand_in_source(session_id, harness, record_path, session_roots)
    if source is None:
        return HandIn(session_id, harness, seen=False, reason=why or "no record found")
    from moxi_sessions import api as sessions

    session_env = stamps
    home = session_env.get("HOME")
    roots, listed = hand_in_roots(session_env), commands(env, session_env)
    stamped, ask_dir = comms_command(session_env), words_dir(session_env)
    calls, results, refused_lines, where = [], {}, set(), None
    kinds = ("tool_call", "tool_result") + (("marker", "hook") if harness == "codex" else ()) \
        + (("message",) if harness == OPENCODE else ())
    try:
        for record in sessions.records(source, kinds=kinds):
            if record.agent_id is not None:
                continue
            if record.kind == "marker":
                said = _cwd_of(record) if record.raw_kind in CODEX_WHERE_KINDS else None
                where = said or where
            elif record.kind == "message":
                where = _opencode_cwd(record) or where
            elif record.kind == "hook":
                if record.outcome == "refused" and record.event == "PreToolUse":
                    refused_lines.add(record.at.get("line"))
            elif record.kind == "tool_result":
                results.setdefault(record.call_id, (_time(record.time),
                                                     record.is_error is True,
                                                     record.at.get("line")))
            else:
                calls.append((record, where))
    except (sessions.Unreadable, OSError) as exc:
        return HandIn(session_id, harness, seen=False, path=path,
                      reason=f"the record can't be read: {exc}")
    if not calls:
        return HandIn(session_id, harness, seen=False, path=path,
                      reason="the record holds no tool calls")
    if harness == "codex" and any(record.name == CODEX_CODE_MODE for record, _ in calls):
        return HandIn(session_id, harness, seen=False, path=path,
                      reason="a code-mode exec call runs calls the record doesn't show")
    steps, known = [], False
    for record, said in calls:
        view = call_view(harness, record.name, record.input, record.server)
        if view is None:
            continue
        known = True
        here = cwd if cwd is not None else (_cwd_of(record) or said)
        if here is None and view[0] != "comms":
            return HandIn(session_id, harness, seen=False, path=path,
                          reason="the record names no folder a call runs in")
        call_id = record.call_id if isinstance(record.call_id, str) else ""
        ended, failed, line = results.get(call_id, (None, False, None))
        completed_write = call_id in results and not failed and line not in refused_lines
        found = _step_kind(view[0], view[1], here, roots, listed, home, stamped,
                           ask_dir, completed_write=completed_write)
        if found is None:
            continue
        start = _time(record.time)
        if ended is None and call_id in results:
            ended = start or 0.0
        steps.append(HandInStep(call_id, view[0], found[0], start, ended, found[1]))
    if not known:
        return HandIn(session_id, harness, seen=False, path=path,
                      reason="none of the record's tool calls is one the stop's allowlist "
                             "knows by name")
    return HandIn(session_id, harness, seen=True, steps=tuple(steps), path=path)


def stop_state(session_id: str, *, harness: str, stamps=None, record_path: str | None = None,
               env=None, session_roots=None) -> StopState:
    """Whether the run has passed its stop mark (`StopState`): its latch, else a request
    in its record at or past the notice mark `stamps` give, in tokens at the session's
    own restart point as it stood when that request was read, bounded by its context
    window as the listener reads it. `threshold` is the mark's tokens after the newest
    request."""
    from collections.abc import Mapping

    from .mark import bound_thresholds, carried_request, selected

    stamps = stamps if isinstance(stamps, Mapping) else {}
    is_latched = latched(harness, session_id, env) is not None
    wanted = selected(stamps)[0]
    if wanted is None:
        return StopState(session_id, harness, latched=is_latched, past_mark=is_latched,
                         reason="no stop mark is stamped")
    source, _path, why = _hand_in_source(session_id, harness, record_path, session_roots)
    if source is None:
        return StopState(session_id, harness, latched=is_latched, past_mark=is_latched,
                         mark=wanted, reason=why or "no record found")
    from moxi_sessions import api as sessions

    from . import thresholds
    calls = []
    try:
        records = sessions.records(source, kinds=("request",))
        fold, past, limit = thresholds.Fold(), False, None
        why = "the record holds no request"
        reported_window = provider = None
        for record in records:
            if record.sidechain is True or record.synthetic is True:
                continue
            if carried_request(record):
                continue
            one = thresholds.call_of(record)
            if one is None:
                continue
            calls.append(one)
            window = getattr(record, "context_window", None)
            if _positive_int(window):
                reported_window = window
            found_provider = getattr(record, "provider", None)
            if isinstance(found_provider, str) and found_provider:
                provider = found_provider
            fold.add(one)
            point = thresholds.point(fold, marks=(wanted,), env=env)
            bound_thresholds(point, hard_mark=None, reported_window=reported_window,
                             provider=provider, env=env)
            found = point.marks[wanted]
            limit, why = found.tokens, found.reason
            past = past or (limit is not None and one.context >= limit)
    except (sessions.Unreadable, OSError) as exc:
        return StopState(session_id, harness, latched=is_latched, past_mark=is_latched,
                         mark=wanted, reason=f"the record can't be read: {exc}")
    return StopState(session_id, harness, latched=is_latched, past_mark=is_latched or past,
                     mark=wanted, context=calls[-1].context if calls else None,
                     threshold=limit, reason=None if limit is not None else why)


# --- logging ----------------------------------------------------------------------------

_said: set[str] = set()


def _warn(kind: str, message: str, *, exc_info: bool = False) -> None:
    """Log `message` once per kind per process."""
    if kind in _said:
        return
    _said.add(kind)
    import logging

    logging.getLogger(LOGGER).warning(message, exc_info=exc_info)


__all__ = ["GUARD_ID", "NAME", "DENY_TEXT_KEY", "STATE_DIR", "SCHEMA", "COMMS_TOOL_PREFIX",
           "WRAP_UP_TOOLS", "SKILL_TOOL", "CONTEXT_KEY", "FORK", "PROJECT_DEPTH",
           "COMMS_VERBS", "COMMANDS", "ESTIMATE_KEY", "NO_HANDOFF_DIR", "state_dir", "latch_file",
           "read_latch", "latched", "latch", "sweep", "reset", "deny_text", "stop_text",
           "fill", "on_for", "judge", "decide", "comms_verb", "estimate_sentence",
           "skill_refusal",
           "skill_files", "skill_forks",
           "ALLOW_COMMANDS_KEY",
           "CHECK_LIMIT_S",
           "CODEX_SHELLS",
           "COMMS_INTERFACE",
           "CommitWatch",
           "HEAD_READ_S",
           "HandIn",
           "HandInStep",
           "KNOWN_TOOLS",
           "OPENCODE_COMMS_TOOLS",
           "SEEN_HARNESSES",
           "STEP_KINDS",
           "STOP_AT_COMMIT_ENV",
           "STOP_ROOT_ENV",
           "SWITCH_ON",
           "StopState",
           "call_view",
           "check_limit",
           "commands",
           "comms_command",
           "hand_in",
           "hand_in_roots",
           "has_commit_switch",
           "message_file_dir",
           "read_head",
           "stop_state",
           "timeout_limit",
           "QUEUE",
           "QUEUE_COMMANDS",
           "RELAUNCH",
           "Rereads",
           "handoff_roots",
           "way_out",
           "words_dir"]
