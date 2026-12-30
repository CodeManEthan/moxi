"""cache's interfaces 1 and 2, the module other Moxi modules reach (`moxi_cache.api`).

cache says what a session's cache is; the caller decides what to do about it. A caller
that has cache as an optional module reaches this module only through
`moxi.modules.load("cache", interface=...).api`. Interface 2 is interface 1 plus
`lifetime_s`, `uncovered`, `uncovered_fix` and `claude_dir_words`. cache 0.1.8 offers
interface 1 and lacks them all, so a caller that uses any of them loads interface 2 and
treats that release as absent.

* `read(harness, session_id, ...)`: one session's `Clock`, for a Claude, Codex, OpenCode or
  Pi session (`HARNESSES`). Never raises.
* `KINDS`: `warm`, `cold`, `fresh`, `no-cache`, `unknown`.
* `CODES`: every reason code a read can carry; every `no-cache` and `unknown` carries one.
* `MISSING`: an `agent_model` the caller did not pass.
* `open_store(learn=...)`: the drift record behind measured lifetimes (`drift.Store`).
* `projects_root(environ)`: sessions' rule for Claude Code's projects root in an
  environment, re-exported, so a caller states a session's root without reaching sessions.
* `Clock`: what `read` gives back.
* `last_requests(harness, session_id, ...)`: the times of a session's newest requests,
  its main conversation's (the clock's request) and each subagent's, as `Requests`
  (`read` or `unknown`, `REQUESTS_KINDS`; one `SubagentRequest` per subagent). Claude,
  Codex and OpenCode sessions. Never raises.
* `lifetime_s(harness, provider, model)` (interface 2): the seconds the lifetime table
  counts for a model, 0 for a free one, None for one with no row.
* `TIMED_HARNESSES`: the harnesses whose live sessions the watcher keeps clock records
  for, so the timer asks about them.
* `TIMED_HEADLESS_HARNESSES`: harnesses whose live sessions the watcher times too, and
  whose cache settings a launcher may offer only where it refuses them on a launch with a
  window. A launcher that knows only `TIMED_HARNESSES` offers neither setting on them.
  No interface number marks it: a caller looks for the name.
* `STORES`: the kinds of session store, beyond each harness's own, whose clock `read`
  reads: `opencode-2`, OpenCode 2's store in `opencode.db`. A host that names the store
  its session is in compares the name with this list; a store it doesn't list has no
  clock here. No interface number marks it either: a caller looks for the name, and a
  cache without it lists none.
* `clock_records()`: every clock record the watcher keeps, as written, for display
  (`moxi cache timers` and cache's page both list them through it).
* `uncovered()` (interface 2): the live Claude sessions with no clock that no account the
  watcher watches covers, or None while the watcher isn't reading.
* `uncovered_fix(entries)` and `claude_dir_words(claude_dir)` (interface 2): cache's fix for some
  uncovered entries and its words for one's folder, so a caller's row says what cache's does.
* `asking(env)`: the names of the timer subscriptions a watcher started now would ask
  about a process with this environment, the list it would write as a clock record's
  `asks`. Starts nothing, writes nothing.
* `segment(session_id, now=None)` and `Segment`: a Claude session's status line segment,
  from the watcher's clock record (`moxi_cache.segment`). Imported on first use, so loading
  this module does not load the segment module, which a renderer loads inside its audit
  hook.
"""

from __future__ import annotations

import time

from moxi_sessions.api import projects_root as _sessions_projects_root

from . import claude, codex, opencode, pi, records
from . import clock as _clock
from . import table as _table
from .clock import (CODES, KINDS, MISSING, NO_CACHE, REQUESTS_KINDS, Clock, Requests,
                    SubagentRequest, unknown, unknown_requests)
from .drift import Store, open_store

#: The harnesses `read` has a clock for.
HARNESSES = (claude.HARNESS, codex.HARNESS, opencode.HARNESS, pi.HARNESS)
#: The harnesses whose live sessions the watcher times: it keeps their clock records,
#: and the timer asks about them.
TIMED_HARNESSES = (claude.HARNESS, opencode.HARNESS)
#: Harnesses whose live sessions the watcher times too, and whose cache settings a
#: launcher may offer only where it refuses them on a launch with a window, where Moxi
#: can't see a half-typed prompt. Kept apart from `TIMED_HARNESSES`, so a launcher that
#: knows only that name offers neither setting on them.
TIMED_HEADLESS_HARNESSES = (codex.HARNESS,)
#: The kinds of session store, beyond each harness's own, whose clock `read` reads.
STORES = (opencode.STORE_2,)


def read(harness, session_id, *, now=None, projects_root=None, turned=True,
         cache_source=None, new_session=False, agent_model=MISSING, bound_at=None,
         store: Store | None = None) -> Clock:
    """One session's cache: its kind, its age, the lifetime it counts, and why.

    `harness` is `claude`, `codex`, `opencode` or `pi`; any other reads `no-cache`, code
    `unknown-harness`. `session_id` is the harness's id for the session (a Claude session,
    a Codex thread, an OpenCode session, a Pi session).

    The session's own evidence for `fresh`: `projects_root` is the Claude projects root the
    session itself stated (`projects_root(environ)` over the environment its launcher
    stamped), `turned` whether a prompt or a turn end has been seen in the session, and
    `new_session` the caller's word that its next delivery starts a new session (with an
    empty `session_id`). For a Claude session that stated no root, the root is sessions'
    (config `claude.projects`). A session id taken from someone's record of a session it
    ran is passed with `projects_root=None` and `turned=True`, so a missing transcript
    reads `unknown`.

    For Codex and OpenCode: `cache_source` is the root the launcher reported (the Codex
    sessions directory, the OpenCode database), `agent_model` the OpenCode launcher's
    report of the default agent and its model, `bound_at` when the session registered with
    the caller, and `store` the drift record (`open_store`); with no store, a Codex model
    on a measured row reads `unknown`. Claude ignores `cache_source`.

    For Pi: `cache_source` is the Pi sessions root the launcher reported (the folder that
    holds the session's file, in either of Pi's layouts); with none, every root sessions
    knows for Pi is asked. Pi reads no `agent_model`, `bound_at` or `store`.

    `turned` defaults to True, `new_session` to False and `agent_model` to not reported,
    so a caller that passes no evidence gets `unknown` for a missing record. An exception
    inside the read is `unknown`, code `read-failed`.
    """
    try:
        return _read(harness, session_id, now=time.time() if now is None else now,
                     projects_root=projects_root, turned=turned, cache_source=cache_source,
                     new_session=new_session, agent_model=agent_model, bound_at=bound_at,
                     store=store)
    except Exception as exc:  # noqa: BLE001 -- any read failure becomes an unknown result
        return unknown(_clock.READ_FAILED,
                       f"the cache read failed ({type(exc).__name__}: {exc})")


def _read(harness, session_id, *, now, projects_root, turned, cache_source, new_session,
          agent_model, bound_at, store) -> Clock:
    if harness == claude.HARNESS:
        return claude.read(session_id, now=now, projects_root=projects_root, turned=turned,
                           new_session=new_session)
    if harness == codex.HARNESS:
        if store is None:
            drift, judged = MISSING, None
        else:
            try:
                table = _table.load_table()
            except _table.TableError as exc:
                return unknown(_clock.TABLE_NOT_LOADED, f"{_table.NOT_LOADED} ({exc})")
            drift = store.view(table)
            judged = store.judged(session_id) if session_id else None
        result = codex.read(session_id, cache_source=cache_source, turned=turned,
                            new_session=new_session, now=now, drift=drift,
                            bound_at=bound_at, judged=judged)
        if store is not None:
            result = store.take(result, table)
        return result
    if harness == opencode.HARNESS:
        return opencode.read(session_id, cache_source=cache_source, turned=turned,
                             new_session=new_session, agent_model=agent_model, now=now)
    if harness == pi.HARNESS:
        return pi.read(session_id, cache_source=cache_source, turned=turned,
                       new_session=new_session, now=now)
    return Clock(NO_CACHE, reason=f"cache has no clock for {harness or 'unknown'} sessions",
                 code=_clock.UNKNOWN_HARNESS)


def last_requests(harness, session_id, *, projects_root=None, cache_source=None,
                  now=None) -> Requests:
    """The times of a session's newest requests: the main conversation's (the request
    `read`'s clock reads) and each subagent's, read through sessions' `subagents` and
    `records_back`.

    `read` with the times (a session with no subagents has none), or `unknown` with a
    code and a reason when a request can't be ruled out: a transcript, a subagent's file
    or the subagents' folder that can't be read, a file with lines that will not parse
    and no request, among the rest `claude.last_requests` names. `projects_root` is the Claude projects root the session stated, as for `read`;
    with None, sessions' root. `now` (epoch seconds, default the time now) judges a stamp
    written too far after it.

    For an OpenCode session, `cache_source` is its database, as for `read`; the main
    session's time is its clock's stamp and each child session's, at any depth, is a
    subagent's (`opencode.last_requests`). For a Codex thread, `cache_source` is the
    sessions folder, as for `read`; the main thread's time is its clock's stamp, read by
    the clock's rule, and each subagent thread's, at any depth, is its own newest request
    (`codex.last_requests`). It takes no drift store and looks up no lifetime, so a model
    with no row, a changed model or a measured row gives its times. Any other `harness`
    reads `unknown`, code `unknown-harness`. An exception inside the read is `unknown`,
    code `read-failed`.
    """
    if harness not in (claude.HARNESS, codex.HARNESS, opencode.HARNESS):
        return unknown_requests(_clock.UNKNOWN_HARNESS, "cache reads the newest requests of "
                                f"claude, codex and opencode sessions only, not "
                                f"{harness or 'unknown'}")
    now = time.time() if now is None else now
    try:
        if harness == codex.HARNESS:
            return codex.last_requests(session_id, cache_source=cache_source, now=now)
        if harness == opencode.HARNESS:
            return opencode.last_requests(session_id, cache_source=cache_source, now=now)
        return claude.last_requests(session_id, now=now, projects_root=projects_root)
    except Exception as exc:  # noqa: BLE001 -- any read failure becomes an unknown result
        return unknown_requests(_clock.READ_FAILED,
                                f"the requests read failed ({type(exc).__name__}: {exc})")


def lifetime_s(harness, provider, model) -> int | None:
    """How long the lifetime table in force (the shipped rows and the user's own) counts a
    model's prompt cache warm: its row's seconds, 0 for a free row (a cold cache costs
    nothing there, so no lifetime is counted), or None when no row covers it.

    It answers for a model, before any session runs on it. `read` answers for a session,
    whose measured row a drift record may have lowered. Claude and Pi sessions' lifetimes
    aren't in the table, so both give None. A table that can't be loaded raises
    `table.TableError`, a `ValueError`: no lifetime is known then, which is not None's "no
    row".
    """
    row = _table.load_table().lookup(harness, provider, model)
    if row is None:
        return None
    return 0 if row.free else row.seconds


def clock_records() -> list[dict]:
    """Every clock record in the watcher's directory that holds to the format
    (`records.valid`), as written, sorted by `session`. A missing or unreadable directory
    gives `[]`.

    A record is for display: it can lag the transcript by a tick, so a caller that decides
    calls `read`. A record an older watcher wrote lacks `warn_before` and `stale_after`
    and is still listed.
    """
    found = []
    try:
        for path in records.record_dir().iterdir():
            if path.suffix == ".json":
                record = records.load(path)
                if record is not None:
                    found.append(record)
    except OSError:
        return []
    return sorted(found, key=lambda record: record["session"])


def uncovered() -> list[dict] | None:
    """The live Claude sessions turns lists that have no clock and that no watched account
    holds, as the watcher's reading names them, so nothing the timer starts acts on them:
    `{"session", "pid", "folder"}` each, `folder` the Claude folder the session uses, or
    None when it can't be read. A list, empty when there is none, while the watcher reads
    (`records.watching` says `fresh`); None when it has stopped, isn't reading or has
    written no reading, since whether it covers a session isn't known then.
    """
    found = records.reading()
    if found is None or (records.watching(found, clock_records(), time.time()).outcome
                         != records.FRESH):
        return None
    return found[records.UNCOVERED]


def uncovered_fix(entries) -> str | None:
    """(interface 2) The fix for uncovered entries as `uncovered` gives them, the words
    cache's own doctor row gives: for a session with a folder, one without, or both;
    None for none. A caller that names some of them gives cache's fix for those."""
    from . import health

    return health.entries_fix(entries)


def claude_dir_words(claude_dir) -> str:
    """(interface 2) An uncovered entry's `folder` as cache's rows name it: `folder ~/...`
    with the home written `~`, or that it can't be read for None."""
    from . import health

    return health.claude_dir_words(claude_dir)


def asking(env) -> tuple[str, ...]:
    """What a watcher started now would write as `asks` for a process whose environment is
    `env`: the sorted names of the subscriptions the timer's own check (`timer.load`)
    accepts at the inputs as they are now, the installed modules' and cache's config's as
    `moxi cache timers` reads them, whose `requires_env` `env` meets (`timer.env_met`).
    Where a process's environment as it started can't be read (Windows, which shows only
    its current one) a subscription with `requires_env` is refused at load, so the
    unconditional names are given. It starts no process and writes no file.
    """
    from . import timer as _timer
    from .cli import _config_entries

    entries, _ = _config_entries()
    loaded = _timer.load(entries)
    return tuple(sorted(s.name for s in loaded.subscriptions if _timer.env_met(s, env)))


def __getattr__(name):
    if name in ("segment", "Segment"):
        from . import segment as _segment

        return getattr(_segment, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def projects_root(env=None) -> str:
    """Claude Code's projects root, `${CLAUDE_CONFIG_DIR:-~/.claude}/projects`, by the
    environment `env` (a session's own); with None, the root for a session that stated
    none. sessions' rule, re-exported."""
    return str(_sessions_projects_root(env))


__all__ = [
    "CODES",
    "Clock",
    "HARNESSES",
    "KINDS",
    "MISSING",
    "REQUESTS_KINDS",
    "Requests",
    "STORES",
    "Segment",
    "SubagentRequest",
    "TIMED_HARNESSES",
    "TIMED_HEADLESS_HARNESSES",
    "asking",
    "claude_dir_words",
    "clock_records",
    "last_requests",
    "lifetime_s",
    "open_store",
    "projects_root",
    "read",
    "segment",
    "uncovered",
    "uncovered_fix",
]
