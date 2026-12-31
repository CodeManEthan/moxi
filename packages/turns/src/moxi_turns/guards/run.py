"""The endpoint's guard runner: the table a harness matches from, and the judges.

The endpoint (the Claude endpoint, or a Codex host) loads the guards that are on at its
start and at each `ready`, and builds one harness's **table** from them: per guard its id,
its patterns for that harness, `who`, `match`, `match_flags`, whether it has a judge, its
`deny`, `wants`, `on_error`, its deadline clamped to `guards.max_wait_ms` and its `step`.
A guard's `sessions` function is asked at the first load only: the runner keeps each
answer, so whether a guard runs by that function is decided once, at the session's start.
A guard that names no pattern for the harness is not in that harness's table. The Claude
runner gets the table over the leg and matches in its own process; a host matches here,
with `decide`.

**Matching.** A guard covers a call when one of its patterns matches the tool name (the
whole name; `*` matches any run of characters, every other character only itself), `who`
matches (`main`: no agent id, `agents`: an agent id, `any`: both; an empty id is the main
loop's), and every `match` regex finds its input field, which must be a string. A field
named `*` instead finds a matching string at any depth of the input, through table values
and list items. The decision for a call: no covering guard lets it run with no trip; else
the first covering data-only guard, in table order, refuses it with its `deny`; else the
covering judge guards are asked, in table order. On a harness of `TOOL_NAMES`, a row's
patterns also hold every other name of each tool one of the guard's patterns matches by any
name, so a guard that names `shell` on OpenCode covers `bash` too, at every point that reads
the table. Only the entries of the step at hand are
matched: a call-step entry at a tool call, an ask-step entry at a permission ask.

**The ask step.** An ask is judged the same way, with the call's `permission_mode`. Only a
refusal reaches the harness: an `Allow` reads as None (logged once per guard), and
neither allow lines nor break lines are carried, since no tool result follows an ask.

**Judging.** Each guard's judge runs on a lane of its own with at most `GUARD_WORKERS`
threads. A call's deadline starts when the ask arrives and covers the wait for a thread
and the judge together. A call that finds every thread busy waits for one; it is broken,
"still judging earlier calls", when its deadline passes first, and at once when every
busy thread's judge has passed its own deadline (hung), since then none can free in time.
A waiting call holds the thread that asked (the leg's request thread) until its deadline
at most, which is at most `guards.max_wait_ms`. A hung judge holds its thread until it
returns: a guard never holds more than `GUARD_WORKERS` threads, and lanes outlive a
reload, so a new table brings no new threads for a hung guard.

**Breaks.** A guard is broken for a call when its judge raised, overran the deadline,
answered something other than None, `Allow` or `Deny`, or its module did not load; or no
thread freed in time. A broken guard lets the call through with one line the model reads
after the tool, unless it declared `on_error = "deny"`, which refuses the call; a refusal
for a judge that did not load also says how to go on: repair or reinstall its module (or
fix its file), or the command that turns the guard off. A guard
its module's file names in `LOG_ONLY_BREAKS` (its entry's `log_only`) gives no such line:
the call runs and the break goes to the log and the doctor alone. Other guards covering
the call are unaffected. Every break leaves a doctor record keyed
`guard:<id>`, the newer replacing the older, and the guard's next clean judge clears it.
A guard on the list that does not load gets one line in the next `ready`'s start context,
once per reason.

**The three guards.** Removal, no-nested-agents and every ask-step guard (which stands for
the bypass-prompt guard) are judged harder than the rest:

- an entry of the three whose judge does not import has not loaded, so its break refuses
  the call whatever its `on_error`;
- a runner made with `watched` false (a run nobody watches: a headless Claude Code
  endpoint, a Codex host with no window, the guards-only ping) gives the three's entries
  `on_error = "deny"`, so a judge that doesn't answer in time refuses the call.

Such a runner also leaves question mode's entry out of its table:
nobody may be at the keyboard to answer a question. A runner that runs under a cloud
session's expectations (`_under_cloud_expectations`: Claude Code says the session is
remote, or the cloud seal stands in its folders) holds out every guard with
`cloud_carried = False` altogether: no entry, no `left_out` row and no problem of its
counts there. A runner made with `in_endpoint` false
(one process a call) leaves out the guards whose state only a session's endpoint keeps
(`ENDPOINT_BOUND`), and refuses nothing in their place. `left_out` holds the entries left
out, so the caller can tell that a call one of them covers was not judged, and `unloaded`
the ids of guards that are on and got no entry.

At each load the runner also works out the record's three facts (`guards.seen.facts`, from
what is configured on, the last record standing in where that can't be told) and the facts
whose stand-ins apply (`stand_in`), and `record_facts` writes the record when turns'
config read. On Codex and OpenCode the stand-ins' entries follow the guards' own
(`guards.seen.stand_ins`), so a guard that is on refuses what it covers even when it, or
turns' config, didn't load; Claude's runner applies its own copies of those rules instead.
A session stamped with a tool list whose table lacks the tool-list guard gets its
stand-in the same way: an entry refusing every call, or on Claude `tool_list` in
`stand_in`, which the runner applies (`moxi_turns.tool_list`). A session stamped with a
run limit whose table lacks `turns.run-limit` gets its stand-in the same way
(`moxi_turns.run_limit`), keeping a reporting child's listed safe `moxi turns report`
command available. On Codex, in a session the launcher stamped (`guards.plain_shell`),
the table ends with the plain-shell check's entry, after the stand-ins, unless every
guard was read and none that is on covers shell commands: it refuses a call that opens a
plain shell, and a break of it lets the call run with its line.

**A process that judges one call and ends** (the guards-only ping) makes its runner with
`warms` false, and has the judges the call needs imported with `load_judges` before their
time starts: each judge's module, and what its guard's file names in `LOADS_FIRST`. One
thread makes the imports in turn, and `ask` waits for them all, each guard until its own
bound before the answer is due (`end`); then it is asked with what has loaded, so an
import that hangs breaks its own guard and the others judge. An import that takes a
`LOAD_SHARE`th of the time is left to go on beside the rest's. The ping may give `reload` the call: a guard that can't
cover it then has neither its switch nor its `sessions` function read (`Loaded.skipped`)
and no row, and every decision on that call is the whole table's (`_needs`).

Threads here are daemon threads, so a hung judge never holds the endpoint's exit.
"""

from __future__ import annotations

import concurrent.futures
import itertools
import logging
import os
import queue
import re
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from . import (MAX_WAIT_KEY, MAX_WAIT_MS, ON_KEY, TOOL_NAMES, Allow, Deny, Found, Loaded,
               On, Prompt, ToolCall, compile_match, is_log_only, judge_of, loads_first)
from .question import GUARD_ID as QUESTION_MODE_ID
from .seen import FACTS

log = logging.getLogger("moxi.turns.guards")

#: The guards that count from what only a session's endpoint knows, by id: a run limit
#: counts a turn's calls and seconds.
ENDPOINT_BOUND = ("turns.run-limit",)
#: The most threads one guard's judge runs on.
GUARD_WORKERS = 4
#: The part of the time until an answer is due after which an import no longer holds up the
#: next guard's: one in this many.
LOAD_SHARE = 4
#: The reason a call is broken when no thread of its guard freed in time.
STILL_JUDGING = "still judging earlier calls"
#: An offering module whose guards take longer than this to import is named in the log
#: (and by the doctor).
IMPORT_WARN_MS = 10.0
#: The doctor record's module and key prefix.
RECORD_MODULE = "turns"
RECORD_PREFIX = "guard:"
#: The problem kinds that mean a guard on the list did not load.
LOAD_KINDS = ("load", "shape", "missing")


def _under_cloud_expectations(env: Mapping[str, str]) -> bool:
    """Whether `env` runs under a Claude Code cloud session's expectations: Claude Code
    says the session is remote (`claude_cloud.is_remote`), or the seal the cloud setup
    script wrote is in `env`'s folders (`claude_cloud.seal_path`)."""
    from .. import claude_cloud

    if claude_cloud.is_remote(env):
        return True
    try:
        return claude_cloud.seal_path(env).exists()
    except Exception:  # noqa: BLE001 - no readable folders, so no seal stands there
        return False


def break_line(guard_id: str, why: str) -> str:
    """The line the model reads after a call a broken guard let through."""
    return f"[turns] guard {guard_id} could not check this call ({why}); it ran unchecked."


def break_deny(guard_id: str, why: str, *, fix: str | None = None) -> str:
    """The refusal of a call whose broken guard declared `on_error = "deny"`, with `fix`,
    how to go on (`unloaded_fix`), after it when given."""
    text = f"turns could not check this call with guard {guard_id} ({why})"
    return text if fix is None else f"{text}. {fix}"


def unloaded_fix(e: "Entry") -> str:
    """How to go on past guard `e`, whose judge did not load: repair or reinstall the
    module or fix the file that holds it, or turn the guard off where one command does."""
    found = e.found
    if found is not None and found.source == "module" and found.module:
        what = f"repair or reinstall module {found.module}"
    elif found is not None and found.path:
        what = f"fix {found.path}"
    else:
        what = "fix what defines it"
    off = _off_fix(e)
    then = ", or turn the guard off: " + " ".join(off) if off else ""
    return f"Its judge could not load; to go on, {what}{then}."


def load_line(guard_id: str, why: str, *, refused: bool = False) -> str:
    """The start-context line for a guard on the list that did not load: the calls it
    covers run unchecked, or, for removal and no-nested-agents (`refused`), are
    refused."""
    then = "are refused until it loads" if refused else "run unchecked"
    return f"[turns] guard {guard_id} could not load ({why}); the calls it covers {then}."


def of_the_three(e: "Entry") -> bool:
    """Whether `e` is the removal guard's, the no-nested-agents guard's or an ask-step
    entry: the guards a failure never leaves off."""
    from .seen import NO_NESTED_AGENTS_ID, REMOVAL_ID

    return e.id in (REMOVAL_ID, NO_NESTED_AGENTS_ID) or e.step == "ask"


def record_key(guard_id: str) -> str:
    return RECORD_PREFIX + guard_id


# -- the table ---------------------------------------------------------------------------

def glob_regex(pattern: str) -> re.Pattern:
    """A tool-name pattern as a regex over the whole name: `*` is any run of characters,
    every other character only itself."""
    return re.compile("".join(".*" if part == "*" else re.escape(part)
                              for part in re.split(r"(\*)", pattern) if part), re.DOTALL)


def _any_string(value: object, rx: re.Pattern) -> bool:
    """Whether `rx` finds a string in `value`, through table values and list items."""
    pending = [value]
    seen: set[int] = set()
    while pending:
        item = pending.pop()
        if isinstance(item, str):
            if rx.search(item) is not None:
                return True
            continue
        if isinstance(item, Mapping):
            marker = id(item)
            if marker in seen:
                continue
            seen.add(marker)
            pending.extend(item.values())
        elif isinstance(item, list):
            marker = id(item)
            if marker in seen:
                continue
            seen.add(marker)
            pending.extend(item)
    return False


@dataclass(frozen=True)
class Entry:
    """One guard's row in a harness's table."""

    id: str
    #: Its tool-name patterns for this harness.
    calls: tuple[str, ...]
    who: str
    match: Mapping[str, str] | None
    match_flags: str
    #: Whether it has a judge; a guard with none refuses with `deny`.
    judge: bool
    deny: str
    wants: tuple[str, ...]
    on_error: str
    #: The judge's bound, clamped to `guards.max_wait_ms`.
    deadline_ms: int
    #: What turned it on: any of `list`, `switch` and `sessions`; `launcher` for the
    #: plain-shell check, which no list or switch names.
    by: tuple[str, ...] = ()
    found: Found | None = field(default=None, repr=False, compare=False)
    _names: tuple[re.Pattern, ...] = field(default=(), repr=False, compare=False)
    _match: Mapping[str, re.Pattern] = field(default_factory=dict, repr=False, compare=False)
    #: `call` or `ask`: the step it runs at.
    step: str = "call"
    #: Its `calls.acp` patterns, matched per call when no harness name was read.
    acp_calls: tuple[str, ...] = ()
    _acp_names: tuple[re.Pattern, ...] = field(default=(), repr=False, compare=False)
    #: Whether only its `calls.acp` patterns apply, matched against the call's ACP kind:
    #: the guard has no entry for a harness whose tool names are read.
    by_kind: bool = False
    #: Whether a break of it gives no line an agent reads (`is_log_only`); a leg form
    #: without the key reads as false.
    log_only: bool = False

    @classmethod
    def of(cls, guard_id: str, data: Mapping[str, Any], *, found: Found | None = None,
           by: tuple[str, ...] = (), acp_calls: tuple[str, ...] = (),
           by_kind: bool = False) -> "Entry":
        """An entry from its leg form (`to_leg`'s keys, `id` given apart). Raises
        `re.error` when a `match` regex does not compile."""
        calls = tuple(data.get("calls") or ())
        match = dict(data["match"]) if data.get("match") else None
        flags = data.get("match_flags") or ""
        rx = re.ASCII | (re.IGNORECASE if flags == "i" else 0)
        return cls(guard_id, calls, data.get("who") or "any", match, flags,
                   bool(data.get("judge")), data.get("deny") or "",
                   tuple(data.get("wants") or ()), data.get("on_error") or "allow",
                   int(data.get("deadline_ms") or 1), tuple(by), found,
                   tuple(glob_regex(p) for p in calls),
                   {k: re.compile(v, rx) for k, v in (match or {}).items()},
                   data.get("step") or "call", tuple(acp_calls),
                   tuple(glob_regex(p) for p in acp_calls), by_kind,
                   data.get("log_only") is True)

    def to_leg(self) -> dict[str, Any]:
        """The entry as the leg carries it: plain JSON."""
        return {"id": self.id, "calls": list(self.calls), "who": self.who,
                "match": dict(self.match) if self.match else None,
                "match_flags": self.match_flags, "judge": self.judge, "deny": self.deny,
                "wants": list(self.wants), "on_error": self.on_error,
                "deadline_ms": self.deadline_ms, "step": self.step,
                "log_only": self.log_only}

    def names(self, tool: str, kind: str | None = None) -> bool:
        """Whether its patterns name `tool`, or the call's ACP `kind` when `by_kind`."""
        if self.by_kind:
            return kind is not None and any(p.fullmatch(kind) for p in self._acp_names)
        return any(p.fullmatch(tool) for p in self._names)

    def covers(self, tool: str, agent_id: str | None, tool_input: Mapping[str, Any],
               *, fallback_tool: str | None = None, kind: str | None = None) -> bool:
        """Whether this guard covers the call (the module's docstring has the rule).
        With `fallback_tool`, only its `calls.acp` patterns are matched, against it."""
        if fallback_tool is not None:
            if not any(p.fullmatch(fallback_tool) for p in self._acp_names):
                return False
        elif not self.names(tool, kind):
            return False
        if self.who == "main" and agent_id:
            return False
        if self.who == "agents" and not agent_id:
            return False
        for name, rx in self._match.items():
            if name == "*":
                if not _any_string(tool_input, rx):
                    return False
                continue
            value = tool_input.get(name) if isinstance(tool_input, Mapping) else None
            if not isinstance(value, str) or rx.search(value) is None:
                return False
        return True


def with_other_names(harness: str, patterns: Iterable[str]) -> tuple[str, ...]:
    """`patterns`, then each other name of a tool of `TOOL_NAMES` one of them matches by
    any of its names, where no pattern matches that name already."""
    out = list(patterns)
    rxs = [glob_regex(p) for p in out]
    for names in TOOL_NAMES.get(harness, ()):
        if any(rx.fullmatch(name) for rx in rxs for name in names):
            out.extend(name for name in names
                       if not any(rx.fullmatch(name) for rx in rxs) and name not in out)
    return tuple(out)


def entry_for(on, harness: str, max_wait_ms: int, *, reads_name: bool = False,
              acp_match: bool = False) -> Entry | None:
    """`on`'s row in `harness`'s table, or None when it names no pattern there. Raises
    `re.error` when a `match` regex does not compile."""
    g = on.guard
    patterns = g.patterns_for(harness, reads_name=reads_name) \
        if acp_match and hasattr(g, "patterns_for") else g.patterns(harness)
    acp_calls = tuple(g.calls.get("acp", ())) \
        if acp_match and isinstance(getattr(g, "calls", None), Mapping) else ()
    if not patterns and not acp_calls:
        return None
    if g.patterns(harness):
        patterns = with_other_names(harness, patterns)
    compile_match(g)                     # the loader checked; this raises if it lied
    return Entry.of(on.id, {
        "calls": patterns, "who": g.who, "match": g.match, "match_flags": g.match_flags,
        "judge": g.judge is not None, "deny": g.deny, "wants": g.wants,
        "on_error": g.on_error, "deadline_ms": g.deadline(max_wait_ms), "step": g.step,
        "log_only": on.found is not None and is_log_only(on.found)},
        found=on.found, by=on.by, acp_calls=acp_calls,
        by_kind=bool(acp_match and reads_name and acp_calls and not g.patterns(harness)))


@dataclass(frozen=True)
class Decision:
    """What a harness does with one call: `covering`, the ids of the guards that cover
    it in table order; `deny`, a data-only guard's refusal; `ask`, the judge guards to
    ask when nothing refused it. Neither: the call runs with no trip."""

    covering: tuple[str, ...] = ()
    deny: str | None = None
    ask: tuple[str, ...] = ()

    @property
    def verdict(self) -> str:
        return "deny" if self.deny is not None else "ask" if self.ask else "next"


def decide(entries: Iterable[Entry], tool: str, agent_id: str | None,
           tool_input: Mapping[str, Any], step: str = "call",
           *, fallback_tool: str | None = None, kind: str | None = None) -> Decision:
    """The decision for one call against a table, by the entries of `step`. With
    `fallback_tool`, each entry is matched by its `calls.acp` patterns alone. `kind` is
    the call's ACP kind, for the entries matched by it."""
    covering = [e for e in entries if e.step == step
                and e.covers(tool, agent_id, tool_input, fallback_tool=fallback_tool,
                             kind=kind)]
    ids = tuple(e.id for e in covering)
    for e in covering:
        if not e.judge:
            return Decision(ids, deny=e.deny)
    return Decision(ids, ask=ids)


# -- the answer --------------------------------------------------------------------------

@dataclass(frozen=True)
class Break:
    """One guard broken for one call: why, whether its break refused the call, and
    whether its entry is `log_only`."""

    id: str
    why: str
    denied: bool
    log_only: bool = False
    #: How to go on, in a refusal for a judge that did not load (`unloaded_fix`).
    fix: str | None = None


@dataclass(frozen=True)
class Answer:
    """The answer to one ask. `deny` refuses the call; else `lines` (the judges' allow
    lines) and `broken` (one line per broken guard that let it through and is not
    `log_only`) go after the
    tool's result, in that order."""

    deny: str | None = None
    lines: tuple[str, ...] = ()
    broken: tuple[str, ...] = ()
    breaks: tuple[Break, ...] = ()
    #: The guards that gave a verdict on the call, whichever it was: none that broke.
    judged: tuple[str, ...] = field(default=(), compare=False)
    #: At the interaction point only: a judge answered `Allow`.
    allowed: bool = False

    def to_leg(self) -> dict[str, Any]:
        out: dict[str, Any] = {"lines": list(self.lines), "broken": list(self.broken)}
        if self.deny is not None:
            out["deny"] = self.deny
        return out


@dataclass(frozen=True)
class _Outcome:
    allow: str | None = None        # an Allow's line
    allowed: bool = False           # it answered Allow
    deny: str | None = None         # a Deny's reason
    why: str | None = None          # a break's reason
    clean: bool = True
    unloaded: bool = False          # the break is a judge that did not import


def _judged(answer: object) -> _Outcome:
    if answer is None:
        return _Outcome()
    if isinstance(answer, Allow):
        if answer.line is None or (isinstance(answer.line, str) and answer.line):
            return _Outcome(allow=answer.line, allowed=True)
        return _Outcome(why=f"it answered Allow with a line that is {type(answer.line).__name__}, "
                            "not text", clean=False)
    if isinstance(answer, Deny):
        if isinstance(answer.reason, str) and answer.reason.strip():
            return _Outcome(deny=answer.reason)
        return _Outcome(why="it answered Deny with no reason", clean=False)
    return _Outcome(why=f"it answered {type(answer).__name__}, not None, Allow or Deny",
                    clean=False)


# -- lanes -------------------------------------------------------------------------------

class _Lane:
    """One guard's threads: at most `GUARD_WORKERS`, each a daemon pulling jobs. `running`
    holds each admitted job's deadline until its judge returns. Every field is guarded by
    the runner's condition."""

    def __init__(self, guard_id: str):
        self.id = guard_id
        self.running: dict[int, float] = {}
        self.threads = 0
        self.idle = 0
        self.jobs: queue.SimpleQueue = queue.SimpleQueue()

    def free(self) -> bool:
        return len(self.running) < GUARD_WORKERS

    def hung(self, now: float) -> bool:
        """Every thread is busy with a judge past its deadline."""
        return not self.free() and all(d <= now for d in self.running.values())

    def next_hang(self, now: float) -> float | None:
        later = [d for d in self.running.values() if d > now]
        return min(later) if later else None


# -- the runner --------------------------------------------------------------------------

#: `() -> (guards.run, guards.max_wait_ms)`.
Settings = Callable[[], "tuple[list[str], int]"]
#: `(text, key, command) -> None` and `(key) -> None`: the doctor's record and clear.
Record = Callable[[str, str, "list[str] | None"], None]
Clear = Callable[[str], None]


class GuardRunner:
    """One endpoint's guards for one harness: the table, the lanes, the records.

    `load(on)` stands in for the loader, `settings()` for turns' config, `record` and
    `clear` for the doctor's, and `clock` for `time.monotonic` (tests). `watched` is
    whether someone attends the session: false gives the three guards' entries
    `on_error = "deny"` and leaves question mode out. `in_endpoint` is whether this runner
    lives as long as the session: false leaves the `ENDPOINT_BOUND` guards out and loads
    the custom files `from_source`. `warms` is whether each load imports the judges on a
    thread of its own; false leaves that to `load_judges`. `seen_path` is the record of
    the last table (`guards.seen`), None for its default path."""

    def __init__(self, harness: str, *, env: Mapping[str, str] | None = None,
                 load: Callable[[list[str]], Loaded] | None = None,
                 settings: Settings | None = None, record: Record | None = None,
                 clear: Clear | None = None, clock: Callable[[], float] = time.monotonic,
                 watched: bool = True, seen_path=None, reads_name: bool = False,
                 acp_match: bool = False, in_endpoint: bool = True, warms: bool = True):
        self.harness = harness
        self.warms = warms
        #: The imports `load_judges` has still to make, and when each one under way began,
        #: by guard; both under the condition.
        self._to_load: list[tuple[Entry, ToolCall]] = []
        self._loading: dict[str, float] = {}
        #: The call `reload` was given, as `(tool, agent id, input)`, while it loads.
        self._for_call: tuple[str, str | None, Mapping[str, Any]] | None = None
        self.in_endpoint = in_endpoint
        #: The entries left out of the table on purpose, as of the last `reload`.
        self.left_out: tuple[Entry, ...] = ()
        #: The ids of guards that are on and got no entry, as of the last `reload`.
        self.unloaded: tuple[str, ...] = ()
        self.reads_name = reads_name
        self.acp_match = acp_match
        self.watched = watched
        self.seen_path = seen_path
        #: The record's three facts as of the last `reload`; all true before the first.
        self.facts: dict[str, bool] = dict.fromkeys(FACTS, True)
        #: The facts whose stand-ins apply, as of the last `reload`.
        self.stand_in: list[str] = []
        self.env = dict(env) if env is not None else None
        self._load = load or self._default_load
        self._settings = settings or self._default_settings
        self._clock = clock
        self._cond = threading.Condition()
        self._entries: tuple[Entry, ...] = ()
        self._by_id: dict[str, Entry] = {}
        self._lanes: dict[str, _Lane] = {}
        #: Judges that did not import for this table, by id: their calls break at once.
        self._dead: dict[str, str] = {}
        #: Load lines said already, and those waiting for the next start context.
        self._said: set[tuple[str, str]] = set()
        self._notes: list[str] = []
        self._loaded: Loaded | None = None
        #: Whether the last `reload` read turns' config; False before the first.
        self.config_ok = False
        #: Whether the last `reload`'s loader answered; False before the first.
        self.load_ok = False
        self._reloaded = False
        self._run_limit_missing = False
        self._jobs = itertools.count(1)
        self._warm: threading.Thread | None = None
        self._closed = False
        #: Guards whose doctor record may stand: unknown at start (an earlier endpoint's
        #: record), so the first clean judge of each clears once.
        self._clean: set[str] = set()
        #: Tool-list stamps keyed by a fork's agent id, for a child fork's list.
        self._fork_lists: dict[str, str] = {}
        #: Guards whose Allow at the ask step was logged.
        self._allowed_at_ask: set[str] = set()
        #: Each `sessions` function's answer for this session, by target, kept from the
        #: first load so a reload asks none again.
        self._sessions: dict[str, tuple[bool, str | None]] = {}
        self._records = _Recorder(record or _doctor_record, clear or _doctor_clear)

    # -- the table ---------------------------------------------------------------------

    @property
    def entries(self) -> tuple[Entry, ...]:
        with self._cond:
            return self._entries

    @property
    def loaded(self) -> Loaded | None:
        return self._loaded

    def table(self) -> list[dict[str, Any]]:
        """The table in the leg's form."""
        return [e.to_leg() for e in self.entries]

    def reload(self, call: tuple[str, str | None, Mapping[str, Any]] | None = None
               ) -> list[dict[str, Any]]:
        """Read `guards.run`, the switches and `guards.max_wait_ms` again, load what they
        name, and make the table; each `sessions` function keeps its first answer.
        `call`, one call's `(tool, agent id, input)`, leaves the guards that can't cover it
        unread and out of the table (`_needs`). Returns the table in the leg's form, and
        sets `config_ok` to whether the config read. Never raises."""
        self._for_call = call
        try:
            on, max_wait = self._settings()
            self.config_ok = True
        except Exception as exc:  # noqa: BLE001 - a bad config costs the list, not the endpoint
            log.warning("guards: turns' config does not read (%s); no guard is on by the list",
                        exc)
            on, max_wait = [], MAX_WAIT_MS
            self.config_ok = False
        try:
            loaded = self._load(list(on))
            known: Loaded | None = loaded
            self.load_ok = True
        except Exception as exc:  # noqa: BLE001 - the loader never raises; be sure
            log.exception("guards: the loader failed")
            loaded = Loaded(problems=())
            # What is on can't be told, so the facts keep the last record's values.
            known = None
            self.load_ok = False
            self._note("guards", f"the loader failed: {type(exc).__name__}: {exc}")
        if self.harness == "claude" and known is not None and _under_cloud_expectations(
                self.env if self.env is not None else os.environ):
            kept = tuple(o for o in loaded.on
                         if getattr(o.guard, "cloud_carried", True) is not False)
            dropped = {o.id for o in loaded.on} - {o.id for o in kept}
            if dropped:
                loaded = replace(loaded, on=kept, problems=tuple(
                    p for p in loaded.problems if p.id not in dropped))
                known = loaded
        from . import seen

        entries: list[Entry] = []
        left_out: list[Entry] = []
        unloaded: list[str] = []
        uncompiled = False
        for o in loaded.on:
            leave_out = (not self.watched and o.id == QUESTION_MODE_ID) \
                or (not self.in_endpoint and o.id in ENDPOINT_BOUND)
            try:
                e = entry_for(o, self.harness, max_wait, reads_name=self.reads_name,
                              acp_match=self.acp_match)
            except re.error as exc:
                unloaded.append(o.id)
                if leave_out:
                    continue
                self._note(o.id, f"its match does not compile: {exc}",
                           refused=o.id in seen.FACT_IDS.values())
                uncompiled = True
                continue
            if e is not None and leave_out:
                left_out.append(e)
            elif e is not None:
                if not self.watched and of_the_three(e):
                    e = replace(e, on_error="deny")
                entries.append(e)
        for p in loaded.problems:
            if p.on and p.kind in LOAD_KINDS:
                self._note(p.id, p.reason, refused=p.id in seen.FACT_IDS.values())
        last = seen.read_record(self._seen_path())
        self.facts = seen.facts(known, last, config_ok=self.config_ok, env=self.env)
        self.stand_in = seen.stand_in(self.facts, known, config_ok=self.config_ok)
        if self.harness != "claude":
            # Claude's runner applies its own copies of the cover rules, by `stand_in`.
            entries.extend(seen.stand_ins(self.facts, known, self.harness,
                                          config_ok=self.config_ok))
        entries.extend(self._tool_list_stand_in(entries))
        if self.in_endpoint:
            entries.extend(self._run_limit_stand_in(entries))
        all_read = self.config_ok and known is not None and not uncompiled \
            and not any(_unread(p) for p in loaded.problems)
        entries.extend(self._plain_shell_check(entries, max_wait, all_read=all_read))
        from .. import run_limit

        run_limit_missing = (
            self.in_endpoint
            and run_limit.stamped(self.env if self.env is not None else os.environ)
            and not any(e.id == run_limit.GUARD_ID for e in entries)
        )
        for module, ms in loaded.import_ms.items():
            if ms > IMPORT_WARN_MS:
                log.warning("guards: module %s's guards took %.1f ms to import (over %.0f)",
                            module, ms, IMPORT_WARN_MS)
        self.left_out, self.unloaded = tuple(left_out), tuple(unloaded)
        with self._cond:
            self._loaded = loaded
            self._entries = tuple(entries)
            self._by_id = {e.id: e for e in entries}
            self._dead = {}
            self._reloaded = True
            self._run_limit_missing = run_limit_missing
            for e in entries:
                self._lanes.setdefault(e.id, _Lane(e.id))
        if self.warms:
            self._warm_judges([e for e in entries if e.judge and e.found is not None])
        return [e.to_leg() for e in entries]

    def _tool_list_stand_in(self, entries: list[Entry]) -> list[Entry]:
        """The tool-list stand-in, for a session stamped with a tool list whose table
        lacks the tool-list guard: on Claude its name in `stand_in`, which the runner
        applies; elsewhere an entry refusing every call."""
        from .. import tool_list

        if not tool_list.stamped(self.env if self.env is not None else os.environ):
            return []
        if any(e.id == tool_list.GUARD_ID for e in entries):
            return []
        self._note(tool_list.GUARD_ID, "it did not load in a session stamped with a tool "
                   "list, so every call is refused", refused=True)
        if self.harness == "claude":
            self.stand_in.append(tool_list.STAND_IN)
            return []
        return [Entry.of(seen_prefix() + tool_list.STAND_IN, {
            "calls": ["*"], "judge": False, "deny": tool_list.NO_GUARD,
            "on_error": "deny", "deadline_ms": 1, "step": "call"})]

    def _run_limit_stand_in(self, entries: list[Entry]) -> list[Entry]:
        """The run-limit stand-in, for a session stamped with a run limit whose table
        lacks the run-limit guard: on Claude its name in `stand_in`, which the runner
        applies; elsewhere an entry refusing every call other than a reporting child's
        listed safe `moxi turns report` command."""
        from .. import run_limit, tool_list
        from . import Guard

        env = self.env if self.env is not None else os.environ
        if not run_limit.stamped(env):
            return []
        if any(e.id == run_limit.GUARD_ID for e in entries):
            return []
        self._note(run_limit.GUARD_ID, "it did not load in a session stamped with a run "
                   "limit, so calls are refused", refused=True)
        if self.harness == "claude":
            self.stand_in.append(run_limit.STAND_IN)
            return []
        tools = tool_list.read_stamp(env.get(tool_list.TOOLS_ENV))
        if tools is not None and run_limit.REPORT_COMMAND in tools.entries:
            guard = Guard(name=run_limit.STAND_IN, calls={self.harness: ("*",)},
                          judge="moxi_turns.run_limit:stand_in_judge", on_error="deny",
                          deadline_ms=1000)
            found = Found(seen_prefix() + run_limit.STAND_IN, guard, "module",
                          module="turns")
            return [Entry.of(found.id, {
                "calls": ["*"], "judge": True, "on_error": "deny",
                "deadline_ms": 1000, "step": "call"}, found=found)]
        return [Entry.of(seen_prefix() + run_limit.STAND_IN, {
            "calls": ["*"], "judge": False, "deny": run_limit.NO_GUARD,
            "on_error": "deny", "deadline_ms": 1, "step": "call"})]

    def _plain_shell_check(self, entries: list[Entry], max_wait_ms: int, *,
                           all_read: bool) -> list[Entry]:
        """The plain-shell check's entry (`guards.plain_shell`), on Codex in a session
        the launcher stamped, unless every guard was read (`all_read`) and none of
        `entries` covers shell commands: a call-step entry naming `Bash`, or `execute`
        over ACP."""
        from . import Guard, plain_shell

        if self.harness != "codex":
            return []
        if not plain_shell.stamped(self.env if self.env is not None else os.environ):
            return []
        if all_read and not any(e.step == "call" and e.names("Bash", "execute")
                                for e in entries):
            return []
        guard = Guard(name=plain_shell.NAME, calls={self.harness: ("Bash",)},
                      match={"command": plain_shell.MATCH}, match_flags="i",
                      judge=plain_shell.JUDGE, on_error="allow",
                      deadline_ms=plain_shell.DEADLINE_MS)
        found = Found(plain_shell.GUARD_ID, guard, "module", module="turns")
        return [Entry.of(found.id, {
            "calls": ["Bash"], "who": guard.who, "match": guard.match, "match_flags": "i",
            "judge": True, "on_error": "allow", "deadline_ms": guard.deadline(max_wait_ms),
            "step": "call"}, found=found, by=(plain_shell.BY,))]

    def take_notes(self) -> list[str]:
        """The start-context lines not said yet: a guard on the list that did not load,
        once per reason. Each is returned once."""
        with self._cond:
            notes, self._notes = self._notes, []
        return notes

    def _note(self, guard_id: str, why: str, *, refused: bool = False) -> None:
        with self._cond:
            if (guard_id, why) in self._said:
                return
            self._said.add((guard_id, why))
            self._notes.append(load_line(guard_id, why, refused=refused))
        log.warning("guards: %s did not load: %s", guard_id, why)

    def _seen_path(self):
        from . import seen

        return self.seen_path if self.seen_path is not None else seen.record_path(self.env)

    def record_facts(self) -> bool:
        """Write the record of the last `reload`'s facts, when turns' config read. A
        config that didn't read writes nothing: the record before it stands. Returns
        whether it wrote; a record that can't be written is logged. Never raises."""
        from . import seen

        if not self.config_ok:
            log.warning("the record of the guard table was not written: turns' config "
                        "does not read")
            return False
        try:
            seen.write_record(self.facts, path=self._seen_path())
        except OSError as exc:
            log.warning("the record of the guard table was not written: %s", exc)
            return False
        return True

    def _warm_judges(self, entries: list[Entry]) -> None:
        """Import the judges off the ask's path, so a first call's deadline is not spent
        on an import. One that does not import breaks every call until the next table,
        and is named in the next start context."""
        if not entries or (self._warm is not None and self._warm.is_alive()):
            return

        def warm() -> None:
            for e in entries:
                self._import_judge(e)

        self._warm = threading.Thread(target=warm, name="turns-guard-import", daemon=True)
        self._warm.start()

    def _import_judge(self, e: Entry) -> bool:
        """Import `e`'s judge; False when it does not import, and then every call it covers
        breaks until the next table."""
        try:
            judge_of(e.found)
        except Exception as exc:  # noqa: BLE001 - any import failure is the guard's
            why = f"its module did not load: {type(exc).__name__}: {exc}"
            with self._cond:
                if self._by_id.get(e.id) is e:
                    self._dead[e.id] = why
            self._note(e.id, why, refused=of_the_three(e))
            return False
        return True

    def load_judges(self, call: ToolCall, ids: Iterable[str]) -> None:
        """Start to import the judges of the guards `ids` names and what each imports for
        `call` (`LOADS_FIRST`), in turn on a thread of their own. `ask` waits for them, so
        its deadlines cover the judging. A `LOADS_FIRST` function that fails is logged, and
        the judge meets the fault itself. Never raises."""
        wanted = set(ids)
        with self._cond:
            self._to_load = [(e, call) for e in self._entries
                             if e.id in wanted and e.judge and e.found is not None]
            self._load_on()

    def _load_on(self) -> None:
        """Under the condition: make the imports still to make on one more thread."""
        job = self._next_load()
        if job is not None:
            threading.Thread(target=self._load_from, args=job, daemon=True,
                             name="turns-guard-load").start()

    def _next_load(self) -> tuple[Entry, ToolCall] | None:
        """Under the condition: the next import, now under way, or None."""
        if not self._to_load:
            return None
        job = self._to_load.pop(0)
        self._loading[job[0].id] = self._clock()
        return job

    def _load_from(self, e: Entry, call: ToolCall) -> None:
        """Import what `e`'s judge needs for `call`, then what is still to import."""
        job: tuple[Entry, ToolCall] | None = (e, call)
        while job is not None:
            e, call = job
            try:
                if self._import_judge(e):
                    first = loads_first(e.found)
                    if first is not None:
                        first(call)
            except BaseException as exc:  # noqa: BLE001 - the judge meets it, in its own time
                log.info("guards: %s's modules did not load first: %s: %s", e.id,
                         type(exc).__name__, exc)
            with self._cond:
                self._loading.pop(e.id, None)
                job = self._next_load()
                self._cond.notify_all()

    def _needs(self) -> Callable[[Found], bool] | None:
        """For the loader: whether a guard could change what is decided about the call
        `reload` was given, or None when every guard could. The guards a missing row of
        which refuses calls (the record's facts, the tool list, the run limit), every
        ask-step guard, and one whose cover can't be worked out are always needed. On
        Codex a command the plain-shell check would cover needs every guard, since the
        check has a row only where some guard covers shell commands."""
        call = self._for_call
        if call is None:
            return None
        tool, agent_id, given = call
        from .. import run_limit, tool_list
        from . import plain_shell, seen

        if self.harness == "codex" and tool == "Bash" and plain_shell.stamped(
                self.env if self.env is not None else os.environ):
            command = given.get("command")
            if not isinstance(command, str) or re.search(
                    plain_shell.MATCH, command, re.ASCII | re.IGNORECASE):
                return None
        always = {*seen.FACT_IDS.values(), run_limit.GUARD_ID, tool_list.GUARD_ID}

        def needs(found: Found) -> bool:
            g = found.guard
            if found.id in always or g.step != "call":
                return True
            try:
                names = with_other_names(self.harness, g.patterns(self.harness))
                if not any(glob_regex(p).fullmatch(tool) for p in names) \
                        or g.who == ("main" if agent_id else "agents"):
                    return False
                if not g.match:
                    return True
                e = entry_for(On(found, ()), self.harness, MAX_WAIT_MS)
                return e is None or e.covers(tool, agent_id, given)
            except Exception:  # noqa: BLE001 - the loader says what is wrong with it
                return True

        return needs

    def set_fork_list(self, agent_id: str, stamp_value: str) -> None:
        """Key one fork agent's tool-list stamp to its id; blank means no private list."""
        with self._cond:
            self._fork_lists[agent_id] = stamp_value

    def clear_fork_list(self, agent_id: str) -> None:
        """Drop one fork agent's tool list."""
        with self._cond:
            self._fork_lists.pop(agent_id, None)

    def fork_list(self, agent_id: str | None) -> str | None:
        """One fork agent's tool-list stamp value, or None."""
        if not agent_id:
            return None
        with self._cond:
            return self._fork_lists.get(agent_id)

    # -- asking ------------------------------------------------------------------------

    def ask(self, call: ToolCall, ids: Iterable[str], step: str = "call", *,
            interaction: bool = False, on_refused: Callable[[str], None] | None = None,
            end: float | None = None, keep_ms: int = 0,
            refused: str | None = None) -> Answer:
        """Judge `call` by the guards `ids` names, each bounded by its deadline from now.
        While `load_judges` imports, each guard waits for it, and its deadline counts from
        the end of the wait. `end` is the time on the runner's clock the answer is due: no
        guard waits past its own bound, and `keep_ms` more, before it, and none judges past
        it. `on_refused` gets each judge's refusal the moment the judge returns, on its
        thread, while the others may still judge; the answer is the same with it or without.
        An id not on the table (it changed at a `ready`), or of another step, is skipped.
        `refused` is the reason the harness's own runner already refused the call with
        (Claude's runner, by its copy of the table): the call stays refused with it, and
        the run limit counts it and answers at its bound with its own words. Never
        raises."""
        t0 = self._clock()
        wanted = list(dict.fromkeys(i for i in ids if isinstance(i, str)))
        fork_stamp = self.fork_list(call.agent_id) if step == "call" else None
        fork_deny: str | None = None
        if fork_stamp is not None:
            from .. import tool_list as turns_tool_list

            # A fork agent is a child: the calls its parent reserves for it stay its own.
            env = {name: value for name, value in dict(call.env or {}).items()
                   if name != turns_tool_list.REFUSE_ENV}
            effective_env = {**env, turns_tool_list.TOOLS_ENV: fork_stamp} \
                if fork_stamp else env
            effective = replace(call, env=effective_env)
            call = effective
            verdict = turns_tool_list.judge(effective)
            if verdict is not None:
                fork_deny = verdict.reason
            # The fork's own list is judged here; leave the session's guard out below.
            wanted = [i for i in wanted if i != turns_tool_list.GUARD_ID]
        with self._cond:
            chosen = [e for e in self._entries if e.id in wanted and e.step == step]
            dead = dict(self._dead)
            closed = self._closed
            reloaded = self._reloaded
            run_limit_missing = self._run_limit_missing
        if step == "call":
            from .. import run_limit

            missing = run_limit_missing if reloaded else self.in_endpoint and \
                run_limit.stamped(call.env if call.env else (
                    self.env if self.env is not None else os.environ))
            if missing and not run_limit.stand_in_admits(call):
                if reloaded:
                    run_limit.mark_refused(call.harness, call.session_id, env=call.env)
                return Answer(deny=run_limit.NO_GUARD)
        for i in wanted:
            if all(e.id != i for e in chosen):
                log.info("guards: asked about %s, which is not on the table; skipped", i)
        outcomes: dict[str, _Outcome] = {}
        futures: dict[str, tuple[concurrent.futures.Future, float]] = {}
        pending: dict[str, float] = {}
        bound_ms = {e.id: e.deadline_ms for e in chosen}
        for e in chosen:
            if not e.judge:
                outcomes[e.id] = _Outcome(deny=e.deny)
            elif closed:
                outcomes[e.id] = _Outcome(why="the endpoint is stopping", clean=False)
            elif e.id in dead:
                outcomes[e.id] = _Outcome(why=dead[e.id], clean=False, unloaded=True)
            else:
                pending[e.id] = t0 + bound_ms[e.id] / 1000
        by_id = {e.id: e for e in chosen}
        late: list[str] = []
        if pending:
            with self._cond:
                last = float("inf") if end is None else end
                # The guards that wait for the imports, and until when at the latest.
                held = {gid: last - (bound_ms[gid] + keep_ms) / 1000 for gid in pending}
                share = (last - t0) / LOAD_SHARE
                while pending:
                    now = self._clock()
                    begun = max(self._loading.values(), default=None)
                    for gid in [g for g, by in held.items() if begun is None or by <= now]:
                        del held[gid]
                        if gid in self._dead:
                            outcomes[gid] = _Outcome(why=self._dead[gid], clean=False,
                                                     unloaded=True)
                            del pending[gid]
                            continue
                        if gid in self._loading or any(e.id == gid for e, _ in self._to_load):
                            late.append(gid)
                        if end is not None:
                            bound_ms[gid] = max(1, min(bound_ms[gid], round((end - now) * 1000)))
                        pending[gid] = now + bound_ms[gid] / 1000
                    if held and self._to_load and begun + share <= now:
                        self._load_on()
                        begun = now
                    for gid in [g for g in pending if g not in held]:
                        lane = self._lanes[gid]
                        if lane.free():
                            per = call if "prompts" in by_id[gid].wants else replace(call, prompts=())
                            futures[gid] = (self._start(lane, by_id[gid], per, pending[gid],
                                                        on_refused), pending[gid])
                            del pending[gid]
                        elif pending[gid] <= now or lane.hung(now):
                            outcomes[gid] = _Outcome(why=STILL_JUDGING, clean=False)
                            del pending[gid]
                    if not pending:
                        break
                    wake = [held.get(gid, due) for gid, due in pending.items()]
                    if held and self._to_load:
                        wake.append(begun + share)
                    for gid in pending:
                        nxt = self._lanes[gid].next_hang(now)
                        if nxt is not None:
                            wake.append(nxt)
                    self._cond.wait(None if min(wake) == float("inf")
                                    else max(0.0, min(wake) - now) + 0.001)
        for gid in late:
            log.warning("guards: the modules of %s's judge were still loading when it was asked",
                        gid)
        for gid, (future, deadline) in futures.items():
            try:
                outcomes[gid] = future.result(timeout=max(0.0, deadline - self._clock()))
            except concurrent.futures.TimeoutError:
                outcomes[gid] = _Outcome(
                    why=f"it took longer than {bound_ms[gid]} ms", clean=False)
        prior = refused if isinstance(refused, str) and refused else fork_deny
        return self._answer(call, chosen, outcomes, step, prior_deny=prior,
                            interaction=interaction)

    def _start(self, lane: _Lane, e: Entry, call: ToolCall, deadline: float,
               on_refused: Callable[[str], None] | None) -> concurrent.futures.Future:
        """Under the condition: admit one job on `lane` and hand it to a thread."""
        job = next(self._jobs)
        lane.running[job] = deadline
        future: concurrent.futures.Future = concurrent.futures.Future()
        lane.jobs.put((job, e, call, future, on_refused))
        if lane.idle == 0 and lane.threads < GUARD_WORKERS:
            lane.threads += 1
            lane.idle += 1
            threading.Thread(target=self._work, args=(lane,), daemon=True,
                             name=f"turns-guard-{lane.id}").start()
        lane.idle -= 1
        return future

    def _work(self, lane: _Lane) -> None:
        while True:
            item = lane.jobs.get()
            if item is None:
                return
            job, e, call, future, on_refused = item
            try:
                outcome = self._judge(e, call)
                if on_refused is not None and outcome.deny is not None:
                    on_refused(outcome.deny)
            except BaseException as exc:  # noqa: BLE001 - a judge's exit is its break
                outcome = _Outcome(why=f"it raised {type(exc).__name__}: {exc}", clean=False)
            with self._cond:
                lane.running.pop(job, None)
                lane.idle += 1
                self._cond.notify_all()
            if not future.done():
                future.set_result(outcome)

    def _judge(self, e: Entry, call: ToolCall) -> _Outcome:
        try:
            fn = judge_of(e.found)
        except Exception as exc:  # noqa: BLE001 - an import failure is the guard's break
            why = f"its module did not load: {type(exc).__name__}: {exc}"
            with self._cond:
                if self._by_id.get(e.id) is e:
                    self._dead[e.id] = why
            return _Outcome(why=why, clean=False, unloaded=True)
        try:
            answer = fn(call)
        except Exception as exc:  # noqa: BLE001 - a judge that raises is broken
            return _Outcome(why=f"it raised {type(exc).__name__}: {exc}", clean=False)
        return _judged(answer)

    def _answer(self, call: ToolCall, chosen: list[Entry],
                outcomes: dict[str, _Outcome], step: str = "call",
                *, prior_deny: str | None = None, interaction: bool = False) -> Answer:
        deny = prior_deny
        lines: list[str] = []
        broken: list[str] = []
        breaks: list[Break] = []
        allowed = False
        for e in chosen:
            o = outcomes.get(e.id)
            if o is None:
                continue
            if o.why is not None:
                denied = e.on_error == "deny" or (o.unloaded and of_the_three(e))
                fix = unloaded_fix(e) if denied and o.unloaded else None
                breaks.append(Break(e.id, o.why, denied, log_only=e.log_only, fix=fix))
                if denied:
                    deny = deny if deny is not None else break_deny(e.id, o.why, fix=fix)
                elif not e.log_only:
                    broken.append(break_line(e.id, o.why))
                self._broke(e, call, o.why, denied=denied, step=step)
                continue
            if e.judge:
                self._judged_clean(e.id)
            if o.deny is not None and deny is None:
                deny = o.deny
            elif o.allow is not None or o.allowed:
                if step == "ask" and interaction:
                    allowed = True
                elif step == "ask":
                    self._allow_at_ask(e.id)
                elif o.allow:
                    lines.append(o.allow)
        if step == "call":
            from .. import run_limit

            limit_outcome = outcomes.get(run_limit.GUARD_ID)
            judged_clean = limit_outcome is not None and limit_outcome.why is None
            if judged_clean and limit_outcome.deny is not None:
                # At a bound the run limit's words to finish come before any other reason.
                deny = limit_outcome.deny
            elif judged_clean and deny is not None:
                run_limit.refuse(call)
            elif judged_clean:
                limit = run_limit.admit(call)
                if isinstance(limit, Deny):
                    deny = limit.reason
                elif isinstance(limit, Allow) and limit.line:
                    lines.append(limit.line)
        judged = tuple(gid for gid, o in outcomes.items() if o.why is None)
        if step == "ask":
            return Answer(deny, (), (), tuple(breaks), judged, allowed=allowed)
        return Answer(deny, tuple(lines), tuple(broken), tuple(breaks), judged)

    def _allow_at_ask(self, guard_id: str) -> None:
        """An `Allow` at the ask step reads as None: logged once per guard."""
        with self._cond:
            if guard_id in self._allowed_at_ask:
                return
            self._allowed_at_ask.add(guard_id)
        log.warning("guards: %s answered Allow at the ask step, which approves nothing; "
                    "the ask was left to the harness", guard_id)

    # -- records -----------------------------------------------------------------------

    def _broke(self, e: Entry, call: ToolCall, why: str, *, denied: bool,
               step: str = "call") -> None:
        if step == "ask":
            what = "was refused" if denied else "was left to the person"
        else:
            what = "was refused" if denied else "ran unchecked"
        log.warning("guards: %s could not check a %s call (%s); it %s", e.id, call.tool, why,
                    what)
        with self._cond:
            self._clean.discard(e.id)
        self._records.put(("record", f"guard {e.id} could not check a {call.tool} call on "
                          f"{self.harness} ({why}); the call {what}", record_key(e.id),
                           _off_fix(e)))

    def _judged_clean(self, guard_id: str) -> None:
        with self._cond:
            if guard_id in self._clean:
                return
            self._clean.add(guard_id)
        self._records.put(("clear", record_key(guard_id)))

    def flush(self, timeout: float = 5.0) -> bool:
        """Wait until every record and clear asked so far is written (tests)."""
        return self._records.flush(timeout)

    def close(self) -> None:
        """Stop taking asks; let idle threads go. A hung judge's thread is a daemon and
        holds nothing past the process."""
        with self._cond:
            if self._closed:
                return
            self._closed = True
            lanes = list(self._lanes.values())
            for lane in lanes:
                for _ in range(lane.threads):
                    lane.jobs.put(None)
            self._cond.notify_all()
        self._records.flush(1.0)
        self._records.close()

    # -- defaults ------------------------------------------------------------------------

    def _default_settings(self) -> tuple[list[str], int]:
        from .. import config

        settings = config.load(self.env)
        return list(settings[ON_KEY]), int(settings[MAX_WAIT_KEY])

    def _default_load(self, on: list[str]) -> Loaded:
        from . import load

        return load(on, sessions=self.sessions_answer, env=self.env,
                    from_source=not self.in_endpoint, needs=self._needs())

    def sessions_answer(self, target: str) -> tuple[bool, str | None]:
        """The `sessions` function `target`'s answer for this runner's session: asked the
        first time, kept after. A function that reads off is logged once."""
        from . import read_sessions

        with self._cond:
            kept = self._sessions.get(target)
        if kept is not None:
            return kept
        got = read_sessions(target, env=self.env)
        with self._cond:
            kept = self._sessions.setdefault(target, got)
        if kept is got and got[1] is not None:
            log.warning("guards: sessions function %s reads off for this session: %s",
                        target, got[1])
        return kept


def _unread(p) -> bool:
    """Whether problem `p` leaves a guard that may be on unread: a module's guards or a
    custom file that didn't load, a guard that is on that didn't, or a switch or a
    `sessions` function that reads it as off though it may be on."""
    return p.kind in ("load", "missing", "switch", "sessions") \
        or (p.kind == "shape" and p.on)


def seen_prefix() -> str:
    """A stand-in entry's id prefix (`guards.seen.STAND_IN_PREFIX`)."""
    from .seen import STAND_IN_PREFIX

    return STAND_IN_PREFIX


def _off_fix(e: Entry) -> list[str] | None:
    """The command that turns guard `e` off: off the list, else its switch off; None
    when only its `sessions` function turned it on."""
    found = e.found
    if "list" in e.by or not e.by:
        entry = found.path if found is not None and found.path else e.id
        return ["moxi", "config", "set", "turns", ON_KEY, "--remove", entry]
    if "switch" in e.by and found is not None and found.module and found.guard.switch:
        return ["moxi", "config", "set", found.module, found.guard.switch, "false"]
    return None


def prompts_of(value: Any) -> tuple[Prompt, ...]:
    """A leg's prompt list (`[{origin, text}]`) as `Prompt`s; malformed entries are
    left out."""
    if not isinstance(value, list):
        return ()
    out = []
    for p in value:
        if isinstance(p, Mapping) and isinstance(p.get("text"), str):
            origin = p.get("origin")
            out.append(Prompt(origin if isinstance(origin, str) and origin else None, p["text"]))
    return tuple(out)


# -- the doctor's records, off the ask's path -------------------------------------------

def _doctor_record(text: str, key: str, command: list[str] | None) -> None:
    from moxi import doctor

    if text.endswith("was refused"):
        problem = "A guard could not check a call, so it was refused"
    elif text.endswith("was left to the person"):
        problem = "A guard could not check a call, so it was left to you"
    else:
        problem = "A guard could not check a call, so it ran unchecked"
    doctor.record(RECORD_MODULE, text, key=key, problem=problem,
                  fix_words="Turn the guard off" if command else None, fix_command=command)


def _doctor_clear(key: str) -> None:
    from moxi import doctor

    doctor.clear(RECORD_MODULE, key)


class _Recorder:
    """One daemon thread that writes the doctor's records in the order they were asked,
    so an ask never waits on a file."""

    def __init__(self, record: Record, clear: Clear):
        self._record, self._clear = record, clear
        self._q: queue.SimpleQueue = queue.SimpleQueue()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def put(self, item: tuple) -> None:
        with self._lock:
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, daemon=True,
                                                name="turns-guard-records")
                self._thread.start()
        self._q.put(item)

    def flush(self, timeout: float) -> bool:
        with self._lock:
            if self._thread is None:
                return True
        done = threading.Event()
        self._q.put(("mark", done))
        return done.wait(timeout)

    def close(self) -> None:
        with self._lock:
            if self._thread is not None:
                self._q.put(None)

    def _run(self) -> None:
        while True:
            item = self._q.get()
            if item is None:
                return
            try:
                if item[0] == "record":
                    self._record(item[1], item[2], item[3])
                elif item[0] == "clear":
                    self._clear(item[1])
                else:
                    item[1].set()
            except Exception:  # noqa: BLE001 - a record that can't be written is logged
                log.exception("guards: a doctor record could not be written")


__all__ = ["ENDPOINT_BOUND", "GUARD_WORKERS", "STILL_JUDGING", "IMPORT_WARN_MS", "RECORD_MODULE",
           "RECORD_PREFIX", "break_line", "break_deny", "load_line", "of_the_three",
           "record_key",
           "glob_regex", "Entry", "entry_for", "Decision", "decide", "Break", "Answer",
           "GuardRunner", "prompts_of", "unloaded_fix"]
