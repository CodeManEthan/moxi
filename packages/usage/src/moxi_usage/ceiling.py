"""The worker ceiling: turns' guard that stops a subagent whose context has grown too far.

turns calls `judge(call)` before each tool call of a subagent, in the session's endpoint,
when the guard `usage.ceiling` is on: by usage's switch `ceiling.enabled` or by turns'
`guards.run`. It answers None (let the call run), `Allow(line)` (run it and add one line
for the model) or `Deny(reason)`, turns' own answers.

**The rule.** The ceiling acts only when it is on and both `ceiling.warn_tokens` and
`ceiling.hard_tokens` are above 0 (both default 0). On with either at 0, every call is
allowed, and the doctor's `marks` row warns.

**Growth** is the agent's current context minus its baseline: the current from sessions'
`last_context` on the agent's own source, the baseline from its `first_context`, read
forward once and held in memory per (session, agent). A context is the size the harness
wrote, cached tokens included; the ceiling works none out. On Grok Build it is a tool
call's `totalTokens`, which holds that model call's output too, so a Grok agent's growth
is off by the difference of its first and newest call's output; elsewhere it is a
request's input tokens. The agent's source is built from the call: on Codex the call's
`record_path` is the agent's own rollout; on Grok the session whose id is the call's
`agent_id`, a subagent being a session of its own; elsewhere it is the session's
`subagents()` entry for the agent, found from the session's own file (on OpenCode its
database, the agent a child session; on Antigravity the child conversation its tracking
file names; on Muse Code the child its `child_session_bound` line names). A Grok agent's
markers and memory are keyed by its own id for both, since the hook in Grok's own folder
names the child as the session and turns' ACP host names the parent. An OpenCode,
Antigravity, Muse or Grok call is read by the allowlist under its harness's own tool names
(`moxi_usage.allowlist.view`), and an OpenCode record once per tool call, request and
marker (`moxi_usage.stop.Rereads`). A GitHub Copilot CLI helper has no file of its own:
its source is its session's one file read for its `agentId`, the `subagents()` entry of
the session or of the helper that started it, and its size the input of its newest
usage line. The guard names no Copilot call (`moxi_usage.guards`); with one named, a
Copilot helper is stopped up to one model call later than elsewhere, since the line with
a call's size reaches the disk shortly after the call's check, and the judge doesn't
wait for it.

**Bands.** The return tools (`ceiling.return_tools`) are allowed before any measurement.
At or above `warn_tokens` of growth, the call that creates the agent's warn marker gets
one added line, `ceiling.warning_text`. At or above `hard_tokens`, a hard marker latches:
from then on every tool is refused with `ceiling.deny_text`, except the return tools and
what the post-ceiling allowlist (`moxi_usage.allowlist`) accepts. The latch is on disk,
so it holds after a compaction shrinks the context and after the endpoint starts again.
Both texts may name `{growth}`, `{current}` and `{hard}`.

**Scopes.** `ceiling.scopes` rows match an agent's first prompt from a line's start; a
matched agent takes the row's `warn_at` and `stop_at`, `<k>x` multiples turned into
tokens from its own calls, latches at a request past `stop_at` or a compaction past
`warn_at`, and with the row's `stop_at_commit` at its first commit after `warn_at`, read
as the stop guard reads it (`moxi_usage.stop.CommitWatch`) from the agent's own record
and the `HEAD` of the folder each of its calls runs in. The record is read first: where
it latches the agent no git is started, and a git with no answer is ended `HEAD_READ_S`
after the check began. An agent latched at a commit stays latched in every process,
whatever folder and `HEAD` its later calls run at, and no git is started for it: `heads`
keeps the latch with the row's name and its `warn_at`, and under another `warn_at` it
counts as none. For a model the table can't price both marks are estimates (`moxi_usage.estimates`), as the stop's are: the warning and each
refusal end with the sentence that says so, and the hard marker keeps what the mark
rested on under `ESTIMATE_KEY`, so a later refusal says the same. Grok writes no priced
request while a turn runs, only a sum over the turn when it ends, which is never a
context and never folded: a Grok agent is judged by the plain marks, and with either at 0
one whose first prompt matches a scope can't be checked (`GROK_SCOPES`).

**Markers** are files under `STATE/usage/ceiling/<session_id>/<agent_id>/`, `warn-<n>`
and `hard-<n>` for the thresholds `n` in force, made private with `moxi.files`, and
`heads` where a scope's commit switch is on. Making an agent's directory first sweeps agent directories older than `ceiling.max_age_days`.

**What raises.** A judge that can't check a call raises, and None means it looked. The
judge raises when usage's config doesn't read; when the session's or the agent's record
can't be found or read, or a size it should give isn't there (sessions' `Unreadable`);
when a scope's mark can't be worked out (the model has no price, or a row of the model
table doesn't read; a mark that is an estimate is worked out), and on Grok for an agent a
scope matches while a plain mark is 0; when a hard marker is there and can't be read and
the record doesn't show the refusal itself; and on any other error of its own. An agent
the ceiling hasn't read before, whose session's listing of subagents read whole and
doesn't hold it yet, is no fault: its record isn't written yet (`_agent_source`). On Grok
there is no such case: Grok writes a call's size before the call's check runs, so a Grok
agent whose own record isn't found raises. An agent whose record holds no size yet has
made no model call, and is no fault. A refusal already earned stands: an agent latched in
memory, by the plain rule's hard marker on disk or at a commit (`heads`), is refused even
when its record can't be read now. A scope's hard marker is named by a mark that only the
record gives, so in a new process it holds once the record reads. A marker that can't be
written is no fault: the verdict stands, held in memory. Each fault is logged once per
kind and process.
The guard's `on_error` is `allow`, so turns lets the call run; the guard is named in
`LOG_ONLY_BREAKS`, so the agent reads nothing of it, and the reason goes to turns' log and
`moxi doctor turns`.

Importing this module imports nothing beyond `_thread` and `os`; the core, sessions and
turns load at the first call that needs them.
"""

from __future__ import annotations

import _thread
import os

#: The guard's id, its name in usage's `GUARDS`, and its switch in usage's settings.
GUARD_ID = "usage.ceiling"
NAME = "ceiling"
SWITCH = "ceiling.enabled"
#: The markers' directory under usage's state directory.
STATE_DIR = "ceiling"
#: The marker kinds.
WARN, HARD = "warn", "hard"
#: The file beside the markers that keeps a scope's commit switch's reads
#: (`moxi_usage.stop.CommitWatch`).
HEADS = "heads"
#: The seconds from the start of a scope's check in which a git asked for `HEAD` answers
#: or is ended: less than the guard's own bound (`moxi_usage.guards`).
HEAD_READ_S = 1.6
#: A scope's marker's key for what an estimated mark rested on.
ESTIMATE_KEY = "estimate"
#: The logger a problem goes to.
LOGGER = "moxi.usage"
_DAY = 86400.0
#: How sessions' `last_context` ends a read that met its byte limit before a size.
_READ_LIMIT = "limit"
#: Grok's harness name: its agent id is a session id of its own.
GROK = "grok"
#: Why a Grok agent that matches a scope can't be judged by it.
GROK_SCOPES = "scopes can't be worked out on Grok while a turn runs"


class Unchecked(Exception):
    """The ceiling could not check a call; the message says why."""


# --- the settings -----------------------------------------------------------------------

class Scope:
    """One first-prompt rule for a seat subagent."""

    __slots__ = ("name", "match", "warn_at", "stop_at", "allow_commands", "stop_at_commit")

    def __init__(self, *, name: str, match, warn_at: str, stop_at: str,
                 allow_commands: tuple[tuple[str, ...], ...] = (),
                 stop_at_commit: bool = False):
        self.name = name
        self.match = match
        self.warn_at = warn_at
        self.stop_at = stop_at
        self.allow_commands = allow_commands
        self.stop_at_commit = stop_at_commit


class Rules:
    """The ceiling's settings, read from usage's config: `warn` and `hard` in tokens of
    growth, the return tools, the two texts, the allowlist's roots and commands,
    and the markers' age in days. `active` is true when both thresholds are above 0."""

    __slots__ = ("on", "warn", "hard", "return_tools", "warning_text", "deny_text",
                 "handoff_roots", "work_roots", "allow_commands", "max_age_days",
                 "scopes")

    def __init__(self, *, enabled: bool = False, warn: int = 0, hard: int = 0,
                 return_tools: tuple[str, ...] = (), warning_text: str = "",
                 deny_text: str = "", handoff_roots: tuple[str, ...] = (),
                 work_roots: tuple[str, ...] = (),
                 allow_commands: tuple[tuple[str, ...], ...] = (),
                 max_age_days: float = 7.0, scopes: tuple[Scope, ...] = ()):
        self.on = enabled
        self.warn = warn
        self.hard = hard
        self.return_tools = return_tools
        self.warning_text = warning_text
        self.deny_text = deny_text
        self.handoff_roots = handoff_roots
        self.work_roots = work_roots
        self.allow_commands = allow_commands
        self.max_age_days = max_age_days
        self.scopes = scopes

    @property
    def active(self) -> bool:
        return bool(self.scopes) or self.warn > 0 and self.hard > 0


def rules_of(settings, *, file=None) -> Rules:
    """`settings`' `ceiling.*` keys as `Rules`. Raises `moxi.config.ConfigError` for a
    root that is not an absolute path (after `~`) or an allowed command that is not a
    non-empty list of words; `CONFIG_CHECK` runs it, so `moxi config set` refuses them
    too."""
    from moxi.config import ConfigError

    where = file if file is not None else getattr(settings, "file", None)

    def roots(key: str) -> tuple[str, ...]:
        out = []
        for n, value in enumerate(settings[key], start=1):
            path = os.path.expanduser(value.strip()) if isinstance(value, str) else ""
            if not os.path.isabs(path):
                raise ConfigError(where, key, f"entry {n}, {value!r}, is not an absolute "
                                  "path", "give each directory from / or ~/")
            out.append(os.path.normpath(path))
        return tuple(out)

    def command_rows(values, key: str) -> tuple[tuple[str, ...], ...]:
        commands = []
        for n, value in enumerate(values, start=1):
            if (not isinstance(value, list) or not value
                    or not all(isinstance(w, str) and w and not w.isspace()
                               for w in value)):
                raise ConfigError(where, key, f"entry {n}, {value!r}, is not a list of "
                                  "words", 'write each as the whole command\'s words, '
                                  'such as ["make", "report"]')
            commands.append(tuple(value))
        return tuple(commands)

    commands = command_rows(settings["ceiling.allow_commands"],
                            "ceiling.allow_commands")
    scopes = []
    names = set()
    import re

    from .thresholds import multiple

    allowed = {"allow_commands", "match", "name", "stop_at", "stop_at_commit", "warn_at"}
    for n, row in enumerate(settings["ceiling.scopes"], start=1):
        key = "ceiling.scopes"
        if not isinstance(row, dict):
            raise ConfigError(where, key, f"entry {n}, {row!r}, is not a table",
                              "write each as a [[ceiling.scopes]] table")
        unknown = sorted(set(row) - allowed)
        if unknown:
            raise ConfigError(where, key, f"entry {n} has unknown keys: "
                              f"{', '.join(unknown)}", f"use only {', '.join(sorted(allowed))}")
        name = row.get("name")
        clean_name = name.strip() if isinstance(name, str) else ""
        if not clean_name or clean_name in names:
            raise ConfigError(where, key, f"entry {n} has name {name!r}",
                              "give each scope one distinct non-empty name")
        pattern = row.get("match")
        if not isinstance(pattern, str) or not pattern:
            raise ConfigError(where, key, f"entry {n} has match {pattern!r}",
                              "give match as a regular expression")
        try:
            compiled = re.compile(rf"(?m)^(?:{pattern})")
        except re.error as exc:
            raise ConfigError(where, key, f"entry {n} has an invalid match: {exc}",
                              "give match as a valid regular expression") from exc
        warn_at, stop_at = row.get("warn_at"), row.get("stop_at")
        warn_multiple, stop_multiple = multiple(warn_at), multiple(stop_at)
        if warn_multiple is None:
            raise ConfigError(where, key, f"entry {n} has warn_at {warn_at!r}",
                              'give a multiple such as "1x"')
        if stop_multiple is None or stop_multiple <= warn_multiple:
            raise ConfigError(where, key, f"entry {n} has stop_at {stop_at!r}",
                              "give a multiple past warn_at")
        scope_commands = command_rows(row.get("allow_commands", []), key)
        at_commit = row.get("stop_at_commit", False)
        if not isinstance(at_commit, bool):
            raise ConfigError(where, key, f"entry {n} has stop_at_commit {at_commit!r}",
                              "give true or false")
        scopes.append(Scope(name=clean_name, match=compiled, warn_at=warn_at,
                            stop_at=stop_at, allow_commands=scope_commands,
                            stop_at_commit=at_commit))
        names.add(clean_name)
    return Rules(enabled=bool(settings[SWITCH]), warn=int(settings["ceiling.warn_tokens"]),
                 hard=int(settings["ceiling.hard_tokens"]),
                 return_tools=tuple(settings["ceiling.return_tools"]),
                 warning_text=settings["ceiling.warning_text"],
                 deny_text=settings["ceiling.deny_text"],
                 handoff_roots=roots("ceiling.handoff_roots"),
                 work_roots=roots("ceiling.work_roots"), allow_commands=commands,
                 max_age_days=float(settings["ceiling.max_age_days"]),
                 scopes=tuple(scopes))


_rules_cache: list = [None, None]


def rules(env=None) -> Rules:
    """The ceiling's settings now, read again only when usage's config file changes.
    Raises `Unchecked` while the config can't be read (logged once)."""
    from moxi.paths import Layout

    path = Layout("usage").config_file(env)
    key = (str(path), _stat(path))
    if _rules_cache[0] != key:
        try:
            from .settings import current

            settings = current(env)
            found = rules_of(settings)
        except Exception as exc:  # noqa: BLE001 - any fault of the config is one
            _fail("config", "usage's config could not be read; the worker ceiling can't "
                            "check a subagent's calls")
            found = f"usage's config can't be read: {exc}"
        _rules_cache[:] = [key, found]
    found = _rules_cache[1]
    if isinstance(found, str):
        raise Unchecked(found)
    return found


def _stat(path) -> tuple | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_size, st.st_mtime_ns, st.st_ino)


# --- per agent, in memory ---------------------------------------------------------------

class _Agent:
    """One agent as the endpoint holds it: its source, its baseline, and the hard
    threshold it latched at with the growth it latched with."""

    __slots__ = ("source", "baseline", "latched", "warned", "cursor", "fold",
                 "open_ids", "context_window", "provider", "prompt", "scope",
                 "scope_checked", "handoff_root", "history_start", "commits", "rereads",
                 "lock", "estimate", "unsized")

    def __init__(self, harness: str | None = None):
        self.source = None
        self.baseline: int | None = None
        self.latched: tuple[int, int] | None = None     # (hard, growth)
        self.warned: int | None = None                  # the warn threshold, once said
        self.cursor: str | None = None
        from .thresholds import Fold

        self.fold = Fold()
        self.open_ids: set[str] = set()
        self.context_window: int | None = None
        self.provider: str | None = None
        self.prompt: str | None = None
        self.scope: Scope | None = None
        self.scope_checked = False
        self.handoff_root: str | None = None
        self.history_start: int | None = None
        self.commits = None
        from .stop import Rereads

        self.rereads = Rereads(harness)
        self.lock = _thread.allocate_lock()
        #: What the scope's latched mark rested on when it was an estimate, else None.
        self.estimate: dict | None = None
        #: Why a finished request of the agent gave no context, while none has, else None.
        self.unsized: str | None = None


_agents: dict[tuple[str, str, str], _Agent] = {}
_lock = _thread.allocate_lock()


def _agent(harness: str, session_id: str, agent_id: str) -> _Agent:
    key = (harness, session_id, agent_id)
    with _lock:
        found = _agents.get(key)
        if found is None:
            found = _agents[key] = _Agent(harness)
        return found


def reset() -> None:
    """Forget every agent and the cached settings (tests; an endpoint never needs it)."""
    with _lock:
        _agents.clear()
    _rules_cache[:] = [None, None]
    _said.clear()


# --- the judge --------------------------------------------------------------------------

def load_first(call) -> None:
    """Import what `judge` imports as it judges `call`, by the call and the scopes, for a
    process that judges one call and ends (turns' `LOADS_FIRST`). It reads usage's config
    and no record, marker or price; a call the ceiling doesn't judge loads no more."""
    if _text(getattr(call, "agent_id", None)) is None:
        return
    r = rules()
    if not r.active or getattr(call, "tool", None) in r.return_tools:
        return
    from .stop import load_reading

    load_reading(call, ("Source", "find", "first_context", "last_context", "records",
                        "records_since", "subagents"),
                 commits=any(scope.stop_at_commit for scope in r.scopes))


def judge(call):
    """turns' judge for `usage.ceiling`: None, `Allow(line)` or `Deny(reason)`. Raises
    what `decide` raises, logged once per kind."""
    try:
        return decide(call)
    except Unchecked:
        raise                                # logged where it was found
    except Exception:
        _fail("judge", "the worker ceiling could not check a call")
        raise


def decide(call, *, now: float | None = None, env=None):
    """The ceiling's answer for one call, as `judge` gives it. `now` is the time the
    markers carry and the sweep reads, the clock when None. Raises `Unchecked`, or the
    error a read met, when it can't check the call (the module's "What raises")."""
    agent_id = _text(getattr(call, "agent_id", None))
    session_id = _text(getattr(call, "session_id", None))
    harness = _text(getattr(call, "harness", None))
    if agent_id is None or session_id is None or harness is None:
        return None
    if harness == GROK:
        session_id = agent_id                # the agent's own session, on both ways in
    r = rules(env)
    if not r.active:
        return None
    if getattr(call, "tool", None) in r.return_tools:
        return None
    if now is None:
        import time

        now = time.time()
    agent = _agent(harness, session_id, agent_id)
    where = marker_dir(session_id, agent_id, env)
    if r.scopes and harness == GROK:
        with agent.lock:
            try:
                _grok_scope_check(agent, call, r, agent_id, where)
            except Exception:
                held = _held_growth(agent, r, where)
                if held is None:
                    raise
                return _wrap_up(call, r, held, None)
    elif r.scopes:
        with agent.lock:
            try:
                scoped = _scope_read(agent, call, r, harness, session_id, agent_id, env,
                                     where)
            except Exception:
                # A refusal already earned stands while the record can't be read.
                held = _held_growth(agent, r, where)
                if held is None:
                    raise
                return _wrap_up(call, r, held, None, scope=agent.scope,
                                handoff_root=agent.handoff_root, estimate=agent.estimate)
            if scoped is not None:
                return _scope_decide(agent, call, r, where, scoped, now=now, env=env)
            if not agent.scope_checked:
                return None                  # its record isn't written yet, or holds no request
    if r.warn <= 0 or r.hard <= 0:
        return None
    unread = None
    if agent.latched is None or agent.latched[0] != r.hard:
        growth = None
        if where is not None:
            try:
                growth = read_hard(where, r.hard)
            except Unchecked as exc:         # the record may show the refusal itself
                unread = exc
        agent.latched = (r.hard, growth) if growth is not None else None
    if agent.latched is not None:
        return _wrap_up(call, r, agent.latched[1], None)
    reading = _measure(agent, call, harness, session_id, agent_id, where)
    if reading is None:
        if unread is not None:
            raise unread
        return None
    current, baseline = reading
    growth = current - baseline
    body = {"growth": growth, "current": current, "baseline": baseline, "at": now}
    if growth >= r.hard:
        if where is not None:
            _mark(where, HARD, r.hard, body, r, now=now, env=env)
        agent.latched = (r.hard, growth)
        return _wrap_up(call, r, growth, current)
    if unread is not None:
        raise unread
    if growth >= r.warn:
        if agent.warned == r.warn:
            return None                      # this endpoint warned it, or saw the marker
        first = _mark(where, WARN, r.warn, body, r, now=now, env=env) \
            if where is not None else None
        if first is None:
            first = agent.warned != r.warn
        agent.warned = r.warn
        if first:
            return _allow(fill(r.warning_text, growth=growth, current=current, hard=r.hard))
    return None


def _held_growth(agent: _Agent, r: Rules, where) -> int | None:
    """The growth an agent already refused was latched with, when its record can't be read:
    held in memory, whether a scope or the plain rule latched it, else in the plain rule's
    hard marker. None when neither shows it; a scope's marker is named by a mark that only
    the record gives."""
    if agent.latched is not None:
        return agent.latched[1]
    if where is None or r.warn <= 0 or r.hard <= 0:
        return None
    try:
        return read_hard(where, r.hard)
    except Unchecked:                        # the caller raises what the record's read met
        return None


def _wrap_up(call, r: Rules, growth: int, current: int | None, *, scope: Scope | None = None,
             handoff_root: str | None = None, estimate: dict | None = None):
    """Past the hard mark: the allowlist's yes lets the call run; else the deny text, and
    for a scope's mark that was an estimate the sentence that says so (`estimate`, what
    it rested on) before the reason."""
    from .allowlist import allowed, view

    env = getattr(call, "env", None)
    home = env.get("HOME") if isinstance(env, dict) else None
    handoff_roots = r.handoff_roots + ((handoff_root,) if handoff_root else ())
    commands = scope.allow_commands if scope is not None else r.allow_commands
    tool, tool_input = view(getattr(call, "harness", None), getattr(call, "tool", None),
                            getattr(call, "input", None))
    ok, why = allowed(tool, tool_input,
                      getattr(call, "cwd", None), handoff_roots=handoff_roots,
                      work_roots=r.work_roots, commands=commands, home=home)
    if ok:
        return None
    text = fill(r.deny_text, growth=growth, current=current, hard=r.hard)
    text += _estimate_sentence(estimate)
    return _deny(f"{text} ({why})" if why else text)


def _estimate_sentence(kept: dict | None) -> str:
    """A space and the sentence for what an estimated mark rested on, else nothing."""
    if kept is None:
        return ""
    from .estimates import sentence_of

    said = sentence_of(kept)
    return f" {said}" if said else ""


def fill(text: str, *, growth: int, current: int | None, hard: int) -> str:
    """`text` with `{growth}`, `{current}` and `{hard}` filled in, as counts with
    thousands commas; text whose braces don't read as those is given as written."""
    values = {"growth": f"{growth:,}", "hard": f"{hard:,}",
              "current": f"{current:,}" if current is not None else "unknown"}
    try:
        return text.format_map(values)
    except (KeyError, ValueError, IndexError, AttributeError):
        return text


def _turns():
    from moxi import modules

    found = modules.load("turns")
    if not found.ok or found.api is None:
        raise LookupError(f"turns is {found.state}: {found.reason}")
    return found.api


def _allow(line: str):
    return _turns().Allow(line)


def _deny(reason: str):
    return _turns().Deny(reason)


# --- reading the agent's context --------------------------------------------------------

def _scope_read(agent: _Agent, call, r: Rules, harness: str, session_id: str,
                agent_id: str, env, where) -> dict | None:
    """Read a scoped agent's own prompt and live restart-point marks, then `HEAD` where
    the scope's commit switch needs it; None while its record isn't written yet
    (`_agent_source`), holds no request, or names no scope. The reading's `fault` says
    why a mark can't be worked out, else None. Raises what a read of the record raises."""
    import time

    head_by = time.monotonic() + HEAD_READ_S
    has_switched_scope = any(scope.stop_at_commit for scope in r.scopes)

    def switched() -> bool:
        return has_switched_scope and (agent.scope.stop_at_commit if agent.scope is not None
                                       else not agent.scope_checked)

    if switched():
        from .stop import CommitWatch

        agent.commits = agent.commits or CommitWatch(
            None if where is None else os.path.join(where, HEADS),
            lambda: _make_dir(where, r, env=env))
    reading = None
    try:
        reading = _scope_record(agent, call, r, harness, session_id, agent_id, env, where,
                                calls=has_switched_scope)
    finally:
        _take_commit_latch(agent, r)
        # Without a reading the record may show this call later, so its read is kept.
        if (agent.commits is not None and switched() and agent.latched is None
                and not (reading and _past_hard(reading))):
            from .stop import read_head

            head = read_head(getattr(call, "cwd", None), head_by - time.monotonic())
            agent.commits.before_call(getattr(call, "tool_use_id", None), head)
            if reading is not None:
                reading["committed"] = agent.commits.record_head(head, head_by)
                reading["by"] = head_by
    return reading


def _take_commit_latch(agent: _Agent, r: Rules) -> None:
    """Take the latch a commit gave the agent in another process, as its commit switch
    keeps it (`CommitWatch.latch`): its own scope's, or while no record says which scope
    that is, the one the latch names."""
    watch = agent.commits
    if watch is None or agent.latched is not None:
        return
    scope, held = agent.scope, watch.latched
    if scope is None and not agent.scope_checked and watch.found is not None:
        held = watch.found["latched"]
        if held is not None:
            scope = next((s for s in r.scopes if s.stop_at_commit and s.name == held.get("scope")
                          and s.warn_at == watch.found["mark"]), None)
    if (scope is None or held is None or not _count(held.get("hard"))
            or not _count(held.get("growth"))):
        return
    if agent.scope is None:
        agent.scope, agent.handoff_root = scope, _text(held.get("root"))
    agent.latched = (held["hard"], held["growth"])
    kept = held.get(ESTIMATE_KEY)
    agent.estimate = kept if isinstance(kept, dict) else None


def _past_hard(reading: dict) -> bool:
    """Whether the record alone latches the agent."""
    return reading["hard"] is not None and (reading["hard_crossed"] or reading["compacted"]
                                            or reading["current"] >= reading["hard"])


def _scope_record(agent: _Agent, call, r: Rules, harness: str, session_id: str,
                  agent_id: str, env, where, *, calls: bool) -> dict | None:
    """`_scope_read`'s reading from the record alone, `committed` False. With `calls` the
    record's tool calls are read too, for the commit switch."""
    from moxi_sessions import api as sessions

    from . import thresholds
    from .mark import bound_thresholds
    from .stop import _table as model_table

    source = agent.source
    if source is None:
        source = agent.source = _agent_source(sessions, call, harness, session_id, agent_id,
                                              seen=_seen(agent, where))
    if source is None:
        return None
    kinds = ("marker", "message", "request") + (("tool_call",) if calls else ())
    batch = sessions.records_since(source, agent.cursor, kinds=kinds)
    if batch.reset:
        agent.cursor = None
        agent.fold = thresholds.Fold()
        agent.open_ids.clear()
        agent.context_window = agent.provider = agent.prompt = None
        agent.scope = None
        agent.scope_checked = False
        agent.handoff_root = None
        agent.history_start = None
        agent.unsized = None
        agent.rereads.clear()
        if agent.commits is not None:
            agent.commits.restart()
    hard_crossed = False
    compacted_past_warn = False

    # One model table for the whole batch: a price or window that changes counts at the
    # next call.
    table = None

    def point_for(scope: Scope):
        nonlocal table
        table = model_table(env) if table is None else table
        point = thresholds.point(agent.fold, marks=(scope.warn_at, scope.stop_at), table=table,
                                 env=env)
        bound_thresholds(point, hard_mark=scope.stop_at,
                         reported_window=agent.context_window,
                         provider=agent.provider, env=env, table=table)
        return point

    for record in batch.records:
        if agent.rereads.again(record):
            continue
        if (record.kind == "marker" and record.marker == "session_meta"
                and _first_line(record)):
            # Only line 1 is this thread's own; a later session_meta is carried from
            # a parent and holds the parent's start.
            start = getattr(record, "extra", {}).get("subagent_history_start_ordinal")
            if _count(start) and start >= 0:
                agent.history_start = start
        ordinal = getattr(record, "extra", {}).get("ordinal")
        if (agent.history_start is not None and _count(ordinal)
                and ordinal < agent.history_start):
            continue
        if record.kind == "message" and agent.prompt is None:
            if (record.role == "user" and record.synthetic is not True
                    and isinstance(record.text, str) and record.text):
                agent.prompt = record.text
                _select_scope(agent, r)
            continue
        if record.kind == "marker" and record.marker == "compaction":
            before = getattr(record, "pre_tokens", None)
            if not _count(before):
                before = agent.fold.last_context or None
            if before is not None and agent.scope is not None and agent.fold.calls:
                point = point_for(agent.scope)
                warn = point.marks[agent.scope.warn_at].tokens
                compacted_past_warn = (compacted_past_warn
                                       or warn is not None and before >= warn)
            continue
        watching = agent.commits if agent.scope is not None \
            and agent.scope.stop_at_commit else None
        if record.kind == "tool_call":
            if watching is not None:
                watching.call(record.call_id)
            continue
        if record.kind != "request":
            continue
        if record.synthetic is True:
            if watching is not None:
                watching.request(None)
            continue
        request_id = record.request_id
        final = record.final is not False
        if request_id in agent.open_ids:
            if final:
                agent.open_ids.discard(request_id)
            if watching is not None:
                watching.request(None)
            continue
        folded = thresholds.call_of(record)
        if folded is None or (folded.cache_read is None and not final):
            if folded is None and final:
                agent.unsized = f"agent {agent_id}'s request does not say its input tokens"
            if watching is not None and final:
                watching.request(None)
            continue
        agent.fold.add(folded)
        if not final:
            agent.open_ids.add(request_id)
        window = getattr(record, "context_window", None)
        if _count(window):
            agent.context_window = window
        provider = getattr(record, "provider", None)
        if isinstance(provider, str) and provider:
            agent.provider = provider
        if agent.scope is not None:
            point = point_for(agent.scope)
            hard = point.marks[agent.scope.stop_at].tokens
            hard_crossed = hard_crossed or hard is not None and folded.context >= hard
            if watching is not None and not watching.crossed:
                warn = point.marks[agent.scope.warn_at].tokens
                watching.request((folded.context, warn, point.model)
                                 if warn is not None and folded.context >= warn else None)
    for request_id in batch.closed:
        agent.open_ids.discard(request_id)
    agent.cursor = batch.cursor
    if agent.prompt is not None and not agent.scope_checked:
        _select_scope(agent, r)
    elif agent.prompt is None and agent.fold.calls:
        agent.scope_checked = True
    scope = agent.scope
    if scope is not None and not agent.fold.calls and agent.unsized is not None:
        _fail("record", "the worker ceiling can't read an agent's context")
        raise Unchecked(agent.unsized)
    if scope is None or not agent.fold.calls:
        return None
    point = point_for(scope)
    warn = point.marks[scope.warn_at].tokens
    hard = point.marks[scope.stop_at].tokens
    kept = None
    if point.estimate is not None and point.estimate.words is not None:
        from .estimates import record

        kept = record(point, agent.provider)
    fault = None
    if warn is None or hard is None:
        missing = scope.warn_at if warn is None else scope.stop_at
        fault = (f"scope {scope.name}'s mark {missing} for "
                 f"{point.model or 'an unnamed model'} can't be worked out: "
                 f"{point.marks[missing].reason}")
    return {"current": agent.fold.last_context, "warn": warn, "hard": hard,
            "hard_crossed": hard_crossed, "compacted": compacted_past_warn,
            "committed": False, "model": point.model, "estimate": kept,
            "fault": fault}


def _grok_scope_check(agent: _Agent, call, r: Rules, agent_id: str, where) -> None:
    """A Grok agent under `ceiling.scopes`: a scope's marks are worked out from priced
    requests, and Grok writes a request only when a turn ends, so the agent is judged by
    the plain marks. With either plain mark at 0, an agent whose first prompt matches a
    scope raises `Unchecked`. The first prompt is read once (`_grok_prompt`); a record
    with no prompt yet names no scope. Raises what finding and reading the record
    raise."""
    from moxi_sessions import api as sessions

    if not agent.scope_checked:
        source = agent.source
        if source is None:
            source = agent.source = _agent_source(sessions, call, GROK, agent_id,
                                                  agent_id, seen=_seen(agent, where))
        agent.prompt = _grok_prompt(sessions, source)
        if agent.prompt is None:
            return
        _select_scope(agent, r)
    if agent.scope is not None and (r.warn <= 0 or r.hard <= 0):
        _fail("mark", "the worker ceiling can't work out a scope's mark on Grok")
        raise Unchecked(f"agent {agent_id} matches scope {agent.scope.name}, and "
                        f"{GROK_SCOPES}; set ceiling.warn_tokens and ceiling.hard_tokens "
                        "to judge it")


def _grok_prompt(sessions, source) -> str | None:
    """A Grok record's first prompt: its first run of the person's message chunks, joined,
    before the first answer, thought or tool call. None while it holds none."""
    parts: list[str] = []
    with sessions.records(source, kinds={"message", "tool_call"}) as read:
        for record in read:
            if (record.kind == "message" and record.role == "user"
                    and record.synthetic is not True and isinstance(record.text, str)):
                parts.append(record.text)
            elif parts:
                break
    text = "".join(parts)
    return text or None


def _select_scope(agent: _Agent, r: Rules) -> None:
    """Match the first prompt once and keep its valid `root` capture."""
    if agent.scope_checked or agent.prompt is None:
        return
    agent.scope_checked = True
    for scope in r.scopes:
        matched = scope.match.search(agent.prompt)
        if matched is None:
            continue
        agent.scope = scope
        root = matched.groupdict().get("root")
        if isinstance(root, str) and os.path.isabs(root) and os.path.isdir(root):
            agent.handoff_root = os.path.normpath(root)
        if agent.commits is not None and scope.stop_at_commit:
            agent.commits.start(scope.warn_at)
        return


def _scope_decide(agent: _Agent, call, r: Rules, where, reading: dict, *, now: float,
                  env):
    """Judge one call under the scope selected from its first prompt."""
    scope = agent.scope
    assert scope is not None
    current, warn, hard = reading["current"], reading["warn"], reading["hard"]
    growth = current - (agent.baseline if agent.baseline is not None else current)
    if agent.baseline is None:
        agent.baseline = current
        growth = 0
    unread = None
    if agent.latched is None and hard is not None and where is not None:
        try:
            doc = _hard_doc(where, hard)
        except Unchecked as exc:             # the record may show the refusal itself
            doc, unread = None, exc
        if doc is not None:
            agent.latched = (hard, doc["growth"])
            kept = doc.get(ESTIMATE_KEY)
            agent.estimate = kept if isinstance(kept, dict) else None
    if agent.latched is not None:
        return _wrap_up(call, r, agent.latched[1], None, scope=scope,
                        handoff_root=agent.handoff_root, estimate=agent.estimate)
    kept = reading.get("estimate")
    if _past_hard(reading) or hard is not None and reading["committed"]:
        body = {"growth": growth, "current": current, "baseline": agent.baseline,
                "at": now, "scope": scope.name}
        if kept is not None:
            body[ESTIMATE_KEY] = kept
        if where is not None:
            _mark(where, HARD, hard, body, r, now=now, env=env)
        agent.latched = (hard, growth)
        agent.estimate = kept
        if reading["committed"]:
            agent.commits.latch({"scope": scope.name, "hard": hard, "growth": growth,
                                 "root": agent.handoff_root, ESTIMATE_KEY: kept},
                                reading["by"])
        return _wrap_up(call, r, growth, current, scope=scope,
                        handoff_root=agent.handoff_root, estimate=kept)
    if unread is not None:
        raise unread
    if reading["fault"] is not None:
        _fail("mark", "the worker ceiling can't work out a scope's mark")
        raise Unchecked(reading["fault"])
    if warn is not None and current >= warn:
        if agent.warned == warn:
            return None
        body = {"growth": growth, "current": current, "baseline": agent.baseline,
                "at": now, "scope": scope.name}
        if kept is not None:
            body[ESTIMATE_KEY] = kept
        first = _mark(where, WARN, warn, body, r, now=now, env=env) \
            if where is not None else None
        if first is None:
            first = agent.warned != warn
        agent.warned = warn
        if first:
            return _allow(fill(r.warning_text, growth=growth, current=current, hard=hard)
                          + _estimate_sentence(kept))
    return None

def _text(value) -> str | None:
    return value if isinstance(value, str) and value else None


def _count(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _first_line(record) -> bool:
    """Whether `record` was read from its file's line 1."""
    line = getattr(getattr(record, "at", None), "get", lambda _key: None)("line")
    return _count(line) and line == 1


def _measure(agent: _Agent, call, harness: str, session_id: str, agent_id: str,
             where=None) -> tuple[int, int] | None:
    """(current, baseline) for the agent, or None while its record isn't written yet
    (`_agent_source`) or holds no size: it has made no model call. Raises `Unchecked`
    when the record can't be found or the newest size is further back than a read goes,
    and what sessions' size read raises (`Unreadable`, when the record can't be read or a
    size it should give isn't there)."""
    from moxi_sessions import api as sessions

    source = agent.source
    if source is None:
        source = agent.source = _agent_source(sessions, call, harness, session_id,
                                              agent_id, seen=_seen(agent, where))
        if source is None:
            return None
    last = sessions.last_context(source)
    current = last.tokens
    if current is None:
        if last.ended == _READ_LIMIT:
            _fail("record", "the worker ceiling can't find an agent's newest size")
            raise Unchecked(f"agent {agent_id}'s newest size is further back than a "
                            "read goes")
        return None                          # it has made no model call yet
    if agent.baseline is None:
        agent.baseline = _first(sessions, source)
        if agent.baseline is None:
            _fail("record", "the worker ceiling can't read an agent's context")
            raise Unchecked(f"agent {agent_id}'s first model call gives no size")
    return current, agent.baseline


def _seen(agent: _Agent, where) -> bool:
    """Whether the agent's own record was read before: by this process, or by any, when
    its marker directory is there."""
    return (agent.baseline is not None or agent.fold.calls > 0 or agent.prompt is not None
            or (where is not None and os.path.isdir(where)))


def _agent_source(sessions, call, harness: str, session_id: str, agent_id: str, *,
                  seen: bool = False):
    """The agent's own source: on Codex the call's `record_path` is its own rollout; on
    Grok the session whose id is the agent's (`_grok_source`); elsewhere the session's
    `subagents()` entry for it.

    None when the agent's record isn't written yet: the session's listing of subagents
    read whole (no part of it unreadable) and doesn't hold the agent, and the agent's
    record was not read before (`seen`, false by default). Never None on Grok. Raises
    `Unchecked` when the session's record can't be found, when a listing or a part of one
    can't be read, when an agent read before is no longer listed, and when a Grok agent's
    record isn't found."""
    path = _text(getattr(call, "record_path", None))
    if harness == "codex" and path is not None:
        return sessions.Source("codex", path, agent_id, agent_id)
    from .context import _source as find_session

    if harness == GROK:
        return _grok_source(sessions, agent_id)
    if path is not None:
        main = sessions.Source(harness, path, session_id)
    else:
        main, _held_by, why = find_session(sessions, session_id, harness)
        if main is None:
            _fail("record", "the worker ceiling can't find a subagent's session")
            raise Unchecked(why)
    if harness == "opencode" and getattr(main, "agent_id", None) == agent_id:
        return main
    entry, whole, why = _find_agent(sessions, main, agent_id)
    if entry is not None:
        return entry.source
    if whole and not seen:
        return None
    _fail("record", "the worker ceiling can't find a subagent's own record")
    raise Unchecked(why if not whole else f"agent {agent_id}, read before, is no longer "
                                          "among the session's subagents")


def _grok_source(sessions, agent_id: str):
    """A Grok subagent's own record: the session whose id is the agent's, which Grok's
    calls name on both ways in (over ACP the call's `agent_id`, in the hook of Grok's own
    folder its `session_id` too). Raises `Unchecked` when no record of that id is found:
    Grok writes a call's size before the call's check runs, so a record that isn't there
    is never one not written yet."""
    from .context import _source as find_session

    found, _held_by, why = find_session(sessions, agent_id, GROK)
    if found is None:
        _fail("record", "the worker ceiling can't find a Grok subagent's own record")
        raise Unchecked(f"Grok agent {agent_id}'s own record: {why}")
    return sessions.Source(GROK, found.path, agent_id, agent_id)


def _find_agent(sessions, source, agent_id: str):
    """`(entry, whole, why)`: the agent's entry among the subagents of `source` and
    theirs, as `moxi_usage.context` looks, or None; whether every listing read whole;
    and why it is not found."""
    from .context import AGENT_DEPTH

    seen: set[str] = set()
    level = [source]
    problems: list[str] = []
    for _ in range(AGENT_DEPTH):
        nested = []
        for parent in level:
            listing = sessions.subagents(parent)
            if listing.state in ("unreadable", "unsupported"):
                problems.append(f"{listing.state}: {listing.reason}")
                continue
            problems.extend(f"{where} can't be read: {why}"
                            for where, why in listing.unreadable_parts)
            for entry in listing:
                if entry.agent_id == agent_id:
                    return entry, True, ""
                if entry.agent_id not in seen:
                    seen.add(entry.agent_id)
                    nested.append(entry)
        if not nested:
            break
        level = nested
    why = f"no agent {agent_id} found among the session's subagents"
    if problems:
        why += f" ({'; '.join(problems)})"
    return None, not problems, why


def _first(sessions, source) -> int | None:
    """The source's first size (sessions' `first_context`), or None when it gives none.
    Raises what that read raises."""
    return sessions.first_context(source).tokens


# --- markers ----------------------------------------------------------------------------

def safe_id(value: object) -> bool:
    """True when `value` can name a directory: letters, digits, `.`, `_`, `-`, not
    starting with a dot."""
    return (isinstance(value, str) and 0 < len(value) <= 200 and value[0] != "."
            and all(c.isalnum() or c in "._-" for c in value))


def state_dir(env=None):
    """`STATE/usage/ceiling`."""
    from moxi.paths import Layout

    return Layout("usage").state_dir(env) / STATE_DIR


def marker_dir(session_id: str, agent_id: str, env=None):
    """The agent's marker directory, or None when an id can't name one."""
    if not (safe_id(session_id) and safe_id(agent_id)):
        return None
    return state_dir(env) / session_id / agent_id


def read_hard(where, hard: int) -> int | None:
    """The growth a valid `hard-<hard>` marker in `where` latched with, or None. Raises
    `Unchecked` for a marker that is there and can't be read (`_hard_doc`)."""
    doc = _hard_doc(where, hard)
    return doc["growth"] if doc is not None else None


def _hard_doc(where, hard: int) -> dict | None:
    """A valid `hard-<hard>` marker in `where`, or None when there is none or it latched
    below `hard`. A scope's marker latched at an estimated mark keeps what the mark rested
    on under `ESTIMATE_KEY`. Raises `Unchecked` for a marker that is there and can't be
    read, or doesn't hold a JSON object (logged once)."""
    import json

    path = os.path.join(where, f"{HARD}-{hard}")
    try:
        with open(path, "rb") as fh:
            doc = json.loads(fh.read(4096))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        _fail("marker", "the worker ceiling can't read an agent's hard marker")
        raise Unchecked(f"the hard marker {path} can't be read: {exc}") from None
    if not isinstance(doc, dict):
        _fail("marker", "the worker ceiling can't read an agent's hard marker")
        raise Unchecked(f"the hard marker {path} holds no JSON object")
    growth = doc.get("growth")
    return doc if _count(growth) and growth >= hard else None


def _make_dir(where, r: Rules, *, now: float | None = None, env=None) -> None:
    """Make the agent's marker directory `where` unless it is there, sweeping old ones
    first."""
    if os.path.isdir(where):
        return
    from moxi import files

    if now is None:
        import time

        now = time.time()
    try:
        sweep(now=now, max_age_days=r.max_age_days, env=env)
    except Exception:  # noqa: BLE001 - a failed sweep never stops a marker
        _fail("sweep", "the worker ceiling's sweep of old markers failed")
    files.private_dir(where)


def _mark(where, kind: str, threshold: int, body: dict, r: Rules, *, now: float,
          env=None) -> bool | None:
    """Make the marker `<kind>-<threshold>` in `where` unless it is there; True only for
    the call that made it. Making the agent's directory sweeps old ones first. None when
    the marker can't be written (logged once): the verdict stands, held in memory."""
    import json

    from moxi import files

    try:
        _make_dir(where, r, now=now, env=env)
        made = []

        def create(old: bytes | None) -> bytes:
            if old is not None:
                return old
            made.append(True)
            return json.dumps({**body, "kind": kind, "threshold": threshold}).encode()

        files.update(os.path.join(where, f"{kind}-{threshold}"), create)
    except Exception:  # noqa: BLE001 - a marker not written leaves the verdict as it is
        _fail("marker-write", "the worker ceiling could not write a marker; its verdict "
                              "stands")
        return None
    return bool(made)


def _newest(path: str) -> float:
    """The newest mtime of a directory and everything under it."""
    newest = os.lstat(path).st_mtime
    for root, dirs, names in os.walk(path):
        for name in (*dirs, *names):
            try:
                newest = max(newest, os.lstat(os.path.join(root, name)).st_mtime)
            except OSError:
                continue
    return newest


def sweep(*, now: float, max_age_days: float, env=None) -> tuple[int, list[str]]:
    """Delete each agent's markers, `ceiling/<session>/<agent>/`, last changed more than
    `max_age_days` days before `now`, and session directories left empty. Never follows
    a link and never raises: returns how many agents were swept and what could not be
    deleted."""
    import shutil

    root = str(state_dir(env))
    oldest = now - max_age_days * _DAY
    problems: list[str] = []
    swept = 0
    try:
        sessions = os.listdir(root)
    except FileNotFoundError:
        return 0, []
    except OSError as exc:
        return 0, [f"{root}: {exc}"]
    for session in sessions:
        top = os.path.join(root, session)
        if os.path.islink(top) or not os.path.isdir(top):
            continue
        try:
            for agent in os.listdir(top):
                where = os.path.join(top, agent)
                if os.path.islink(where) or not os.path.isdir(where):
                    continue
                if _newest(where) < oldest:
                    shutil.rmtree(where)
                    swept += 1
            if not os.listdir(top):
                os.rmdir(top)
        except FileNotFoundError:
            continue
        except OSError as exc:
            problems.append(f"{top}: {exc}")
    return swept, problems


class Latched:
    """One agent whose hard marker has latched: its session, its id, the growth and
    threshold it latched at, and when."""

    __slots__ = ("session_id", "agent_id", "growth", "threshold", "at")

    def __init__(self, session_id: str, agent_id: str, growth: int | None,
                 threshold: int | None, at: float | None):
        self.session_id = session_id
        self.agent_id = agent_id
        self.growth = growth
        self.threshold = threshold
        self.at = at

    def as_dict(self) -> dict:
        return {name: getattr(self, name) for name in self.__slots__}


def latched(env=None) -> list[Latched]:
    """Every agent with a hard marker on disk, newest first."""
    import json

    root = str(state_dir(env))
    out: list[Latched] = []
    try:
        sessions = sorted(os.listdir(root))
    except OSError:
        return out
    for session in sessions:
        try:
            agents = sorted(os.listdir(os.path.join(root, session)))
        except OSError:
            continue
        for agent in agents:
            where = os.path.join(root, session, agent)
            try:
                names = sorted(n for n in os.listdir(where) if n.startswith(f"{HARD}-")
                               and not n.endswith(".lock"))
            except OSError:
                continue
            for name in names:
                try:
                    with open(os.path.join(where, name), "rb") as fh:
                        doc = json.loads(fh.read(4096))
                except (OSError, ValueError):
                    doc = {}
                doc = doc if isinstance(doc, dict) else {}
                growth, at = doc.get("growth"), doc.get("at")
                threshold = name.partition("-")[2]
                out.append(Latched(session, agent, growth if _count(growth) else None,
                                   int(threshold) if threshold.isdigit() else None,
                                   float(at) if isinstance(at, (int, float)) else None))
    out.sort(key=lambda item: -(item.at or 0.0))
    return out


# --- logging ----------------------------------------------------------------------------

_said: set[str] = set()


def _fail(kind: str, message: str) -> None:
    """Log `message`, with the exception being handled when there is one, once per kind
    per process."""
    if kind in _said:
        return
    _said.add(kind)
    import logging
    import sys

    logging.getLogger(LOGGER).warning(message, exc_info=sys.exc_info()[0] is not None)


__all__ = ["GUARD_ID", "NAME", "SWITCH", "STATE_DIR", "WARN", "HARD", "Rules", "Unchecked",
           "rules",
           "rules_of", "judge", "decide", "fill", "safe_id", "state_dir", "marker_dir",
           "read_hard", "sweep", "Latched", "latched", "reset"]
