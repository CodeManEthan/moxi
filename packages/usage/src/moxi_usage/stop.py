"""The stop mark: the latch a session's stop fires, and turns' guard that holds a stopped
session to wrap-up.

A launch with a stop mark stamps `MOXI_USAGE_STOP_AT`, the mark (a multiple `<k>x`,
`moxi_usage.thresholds.cost_multiple`). A self-relaunch stop stamps
`MOXI_USAGE_STOP_HANDOFFS`, the launch's handoff folder. A queue stop stamps
`MOXI_USAGE_STOP_WAY_OUT=queue` and `MOXI_USAGE_STOP_HANDOFF`, its exact run hand-off
file; that file's parent is its sole hand-off root. usage's warn-at listener
(`moxi_usage.mark`) measures the main session
against the mark's threshold, and the first reading at or above it fires the stop: it
writes the latch, `STATE/usage/stop/<harness>-<session_id>.json`, and adds one line for
the model, the stop text. A fired stop never re-arms: a compaction that shrinks the context
leaves it latched, the endpoint's `gone` leaves the file in place, so a resume of the same
session stays stopped, and only the doctor's `marks` sweep removes it, after
`marks.max_age_days`.

**The guard** `usage.stop` covers every tool call of the main loop on Claude, and runs
only in a session whose launch stamped a stop mark (`on_for`), so it costs nothing on any
other. Before judging each call it reads what the session's record gained since the last
call. A request at the hard mark, or a compaction after the warn mark, writes the latch;
the after-tool listener remains a second writer. With no latch it allows. Latched, it
allows only:

* what the allowlist (`moxi_usage.allowlist`) allows with the stamped handoff folder as
  its one hand-off root and no work root: git's wrap-up forms in the session's working
  directory, `Write`, `Edit` and bounded `Read` of `.md` files under the folder, and the
  commands `COMMANDS`, where `<handoff>` is a path under the folder by the hand-off rule;
* comms' MCP tools (server `comms`), and `moxi comms <verb> ...` on the shell for the
  message verbs `COMMS_VERBS`, written bare and passing the allowlist's lexer;
* the tools `WRAP_UP_TOOLS`: `Skill`, so a handoff skill can be loaded, and `ToolSearch`,
  so comms' MCP tools can be loaded where Claude Code holds them back. Neither acts on its
  own: a tool `ToolSearch` loads is judged by this guard when it is called. A skill acts
  on its own when it runs forked in a subagent (`context: fork` in its frontmatter), and
  a subagent's calls are not this guard's, so `Skill` is allowed only for a skill that
  runs inline (`skill_refusal`): one whose file is found where Claude Code finds skills
  and none of whose files forks. A skill with no file found (Claude Code's own bundled
  skills, a managed or `--add-dir` one) can't be told, and is refused.

Everything else is refused with the mode's words and the allowlist's reason in brackets.
Self-relaunch keeps `stop.deny_text`, its `{mark}` and `{folder}` filled in. Queue mode
tells the model to return for a new queue run and omits self-relaunch from its command
allowlist. A subagent's calls are not the guard's: the stop
measures the main context, which only the main loop's calls grow.

**Fail open.** A latch that can't be read is no latch, and the guard's breaks let the call
run; each is logged once per kind.

Importing this module imports nothing beyond `_thread`, `os` and usage's `mark`; the core
and the allowlist load at the first call that needs them.
"""

from __future__ import annotations

import _thread
import os

from .mark import (QUEUE_STOP_WAY_OUT, STOP_AT_ENV, STOP_HANDOFF_ENV, STOP_HANDOFFS_ENV,
                   STOP_WAY_OUT_ENV, safe_id, stop_selected)

#: The guard's id and its name in usage's `GUARDS`.
GUARD_ID = "usage.stop"
NAME = "stop"
#: The setting that holds the refusal's words.
DENY_TEXT_KEY = "stop.deny_text"
#: The latches' directory under usage's state directory, and a latch's schema.
STATE_DIR = "stop"
SCHEMA = 1
#: The prefix of comms' MCP tools in a Claude session (`mcp__<server>__<tool>`).
COMMS_TOOL_PREFIX = "mcp__comms__"
#: The tools a stopped session may call: they load a skill or a tool's schema and act on
#: nothing themselves. `Skill` only for a skill that runs inline (`skill_refusal`).
SKILL_TOOL = "Skill"
WRAP_UP_TOOLS = (SKILL_TOOL, "ToolSearch")
#: A skill's frontmatter key, and its value that runs the skill forked in a subagent.
CONTEXT_KEY, FORK = "context", "fork"
#: The comms verbs a stopped session may run on the shell: its message verbs.
COMMS_VERBS = ("send", "reply", "agents", "whoami", "history", "remove")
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
                 "lock")

    def __init__(self):
        from .thresholds import Fold

        self.source = None
        self.cursor: str | None = None
        self.fold = Fold()
        self.open_ids: set[str] = set()
        self.context_window: int | None = None
        self.provider: str | None = None
        self.lock = _thread.allocate_lock()


_record_readers: dict[tuple[str, str], _RecordReader] = {}


def latched(harness: str, session_id: str, env=None) -> dict | None:
    """The session's latch, or None when it has none: held in memory once found, else one
    `stat` of its file. A file that is there and can't be read is no latch (logged
    once)."""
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
        _warn("latch", f"the stop latch {path} can't be read; it counts as no latch")
        return None
    with _lock:
        _latched[key] = found
    return found


def latch(harness: str, session_id: str, *, mark: str, tokens: int, threshold: int,
          model: str | None, at: float, purpose: str = RELAUNCH, env=None) -> bool:
    """Write the session's latch unless a readable one is there; True only for the call
    that wrote it. The latch is held in memory either way."""
    path = latch_file(harness, session_id, env)
    if path is None:
        return False
    import json

    from moxi.files import update

    body = {"schema": SCHEMA, "harness": harness, "session_id": session_id, "mark": mark,
            "tokens": tokens, "threshold": threshold, "model": model, "fired_at": at,
            "purpose": purpose if purpose in (QUEUE, RELAUNCH) else RELAUNCH}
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


def deny_text(env=None) -> str:
    """`stop.deny_text` now, read again only when usage's config file changes; the
    shipped default when the config can't be read (logged once)."""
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
            text = current(env)[DENY_TEXT_KEY]
        except Exception:  # noqa: BLE001 - an unreadable config keeps the shipped words
            _warn("config", "usage's config could not be read; the stop uses its shipped "
                            "words", exc_info=True)
            text = schema().keys[DENY_TEXT_KEY].default
        _text_cache[:] = [key, text]
    return _text_cache[1]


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


def judge(call):
    """turns' judge for `usage.stop`: None, or turns' `Deny(reason)`."""
    try:
        reason = decide(call)
    except Exception:  # noqa: BLE001 - fail open
        _warn("judge", "the stop could not judge a call; it was allowed", exc_info=True)
        return None
    if reason is None:
        return None
    from moxi import modules

    return modules.load("turns").api.Deny(reason)


def decide(call, *, env=None) -> str | None:
    """The refusal for `call`, or None to let it run, as `judge` gives it but letting
    errors out. `env` locates usage's state and config, the process's when None."""
    if getattr(call, "agent_id", None):
        return None
    harness, session_id = getattr(call, "harness", None), getattr(call, "session_id", None)
    if not isinstance(harness, str) or not isinstance(session_id, str):
        return None
    held = latched(harness, session_id, env)
    if held is None:
        session_env = getattr(call, "env", None)
        from collections.abc import Mapping

        session_env = session_env if isinstance(session_env, Mapping) else {}
        hard_mark = stop_selected(session_env)
        if hard_mark is not None:
            cause = _read_cause(call, hard_mark, session_env, env)
            if cause is not None:
                mark_name, tokens, threshold, model, at = cause
                latch(harness, session_id, mark=mark_name, tokens=tokens,
                      threshold=threshold, model=model, at=at,
                      purpose=way_out(session_env), env=env)
                held = latched(harness, session_id, env)
    if held is None:
        return None
    tool = getattr(call, "tool", None)
    from collections.abc import Mapping

    session_env = getattr(call, "env", None)
    session_env = session_env if isinstance(session_env, Mapping) else {}
    if tool == SKILL_TOOL:
        why = skill_refusal(getattr(call, "input", None), getattr(call, "cwd", None),
                            session_env)
        return None if why is None else f"{stop_text(session_env, env)} ({why})"
    if isinstance(tool, str) and (tool.startswith(COMMS_TOOL_PREFIX)
                                  or tool in WRAP_UP_TOOLS):
        return None
    home = session_env.get("HOME")
    tool_input = getattr(call, "input", None)
    from .allowlist import allowed

    ok, why = allowed(tool, tool_input, getattr(call, "cwd", None),
                      handoff_roots=handoff_roots(session_env), work_roots=(),
                      commands=QUEUE_COMMANDS if way_out(session_env) == QUEUE else COMMANDS,
                      home=home)
    if ok:
        return None
    if tool == "Bash" and isinstance(tool_input, Mapping) and comms_verb(
            tool_input.get("command"), home):
        return None
    text = stop_text(session_env, env)
    return f"{text} ({why})" if why else text


def _read_cause(call, hard_mark: str, session_env, env) -> tuple | None:
    """The first hard request or post-warn compaction in the record gained by `call`."""
    harness = call.harness
    session_id = call.session_id
    key = (harness, session_id)
    with _lock:
        reader = _record_readers.get(key)
        if reader is None:
            reader = _record_readers[key] = _RecordReader()
    with reader.lock:
        return _read_cause_locked(reader, call, hard_mark, session_env, env)


def _read_cause_locked(reader: _RecordReader, call, hard_mark: str, session_env,
                       env) -> tuple | None:
    """`_read_cause` with the run's reader held."""
    source = _record_source(reader, call)
    if source is None:
        return None
    from moxi_sessions import api as sessions

    from . import thresholds
    from .mark import bound_thresholds, carried_request, selected

    batch = sessions.records_since(source, reader.cursor, kinds=("marker", "request"))
    if batch.reset:
        reader.cursor = None
        reader.fold = thresholds.Fold()
        reader.open_ids.clear()
        reader.context_window = reader.provider = None
    warn_mark = selected(session_env)[0]
    cause = None
    for record in batch.records:
        if record.kind == "request":
            if record.sidechain is True or record.synthetic is True:
                continue
            if carried_request(record):
                continue
            request_id = record.request_id
            final = record.final is not False
            if request_id in reader.open_ids:
                if final:
                    reader.open_ids.discard(request_id)
                continue
            folded = thresholds.call_of(record)
            if folded is None or (folded.cache_read is None and not final):
                continue
            reader.fold.add(folded)
            if not final:
                reader.open_ids.add(request_id)
            _record_facts(reader, record)
            point = thresholds.point(reader.fold, marks=(hard_mark,), env=env)
            bound_thresholds(point, hard_mark=hard_mark,
                             reported_window=reader.context_window,
                             provider=reader.provider, env=env)
            limit = point.marks[hard_mark].tokens
            if cause is None and limit is not None and folded.context >= limit:
                cause = (hard_mark, folded.context, limit, point.model,
                         _record_time(record))
            continue
        if record.kind == "marker" and record.marker == "compaction" and warn_mark:
            point = thresholds.point(reader.fold, marks=(warn_mark,), env=env)
            bound_thresholds(point, hard_mark=None, reported_window=reader.context_window,
                             provider=reader.provider, env=env)
            limit = point.marks[warn_mark].tokens
            before = getattr(record, "pre_tokens", None)
            if not _positive_int(before):
                before = reader.fold.last_context or None
            if cause is None and limit is not None and before is not None and before >= limit:
                cause = (warn_mark, before, limit, point.model, _record_time(record))
    for request_id in batch.closed:
        reader.open_ids.discard(request_id)
    reader.cursor = batch.cursor
    return cause


def _record_source(reader: _RecordReader, call):
    if reader.source is not None:
        return reader.source
    path = getattr(call, "record_path", None)
    if isinstance(path, str) and path:
        from moxi_sessions.api import Source

        reader.source = Source(call.harness, path, call.session_id)
        return reader.source
    from moxi_sessions import api as sessions

    from .context import _source

    found, _held_by, _why = _source(sessions, call.session_id, call.harness)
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


def comms_verb(command: object, home: str | None = None) -> bool:
    """Whether `command` is `moxi comms <verb> ...` for one of `COMMS_VERBS`, written bare
    (no `cd <dir> &&`) and passing the allowlist's lexer."""
    from .allowlist import AND, Refused, lex

    if not isinstance(command, str):
        return False
    if not isinstance(home, str) or not os.path.isabs(home):
        home = os.path.expanduser("~")
    try:
        words = lex(command, home)
    except Refused:
        return False
    if any(word is AND for word in words):
        return False
    return words[:2] == ["moxi", "comms"] and len(words) >= 3 and words[2] in COMMS_VERBS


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


# --- logging ----------------------------------------------------------------------------

_said: set[str] = set()


def _warn(kind: str, message: str, *, exc_info: bool = False) -> None:
    """Log `message` once per kind per process."""
    if kind in _said:
        return
    _said.add(kind)
    import logging

    logging.getLogger(LOGGER).warning(message, exc_info=exc_info)


__all__ = [
    "COMMANDS",
    "COMMS_TOOL_PREFIX",
    "COMMS_VERBS",
    "CONTEXT_KEY",
    "DENY_TEXT_KEY",
    "FORK",
    "GUARD_ID",
    "NO_HANDOFF_DIR",
    "PROJECT_DEPTH",
    "QUEUE",
    "QUEUE_COMMANDS",
    "RELAUNCH",
    "SCHEMA",
    "SKILL_TOOL",
    "STATE_DIR",
    "WRAP_UP_TOOLS",
    "comms_verb",
    "decide",
    "deny_text",
    "fill",
    "handoff_roots",
    "judge",
    "latch",
    "latch_file",
    "latched",
    "on_for",
    "read_latch",
    "reset",
    "skill_files",
    "skill_forks",
    "skill_refusal",
    "state_dir",
    "stop_text",
    "sweep",
    "way_out",
]
