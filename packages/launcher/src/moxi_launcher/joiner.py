"""The joiner: what Home's Sessions row shows of each running launch beyond the launch
log, read off the page server's poller (`pagehandlers`, `/api/running` and the stream's
topic `running`).

**A pass** takes the newest `JOIN_MAX` live launches (`api.running`) and reads each one's
facts on a pool of `JOIN_THREADS` threads, with a deadline `JOIN_BUDGET_S` seconds after
the pass has taken its launches and loaded the modules it reads through. A launch's
worker runs each read of `READS` in turn, and every call a read makes goes through
`Pass.call`, which looks at the deadline first and raises `Late` past it: a worker makes
no new call once the deadline has passed, so it ends within the deadline and the one
call it was in. At the deadline the pass publishes what finished. A
launch whose worker had not finished keeps the facts last read for it, for `JOIN_KEEP_S`
seconds from when they were read, and has none after that; so does a launch whose
session id is still the one they were read for. A launch past the newest `JOIN_MAX` has
none. `run` returns only when every worker thread of the pass has ended, so one pass
runs at a time.

What a pass reads, each only when its module is installed:

* `cache`: cache's read of the session's clock (`recycle.cache_read`), local file reads.
  A Codex session is read with the pass's one read-only drift store (`recycle.drift_store`,
  opened at the first Codex launch the pass reads), as keep-warm's ask reads it. `state` is `warm` or `cold` (any other kind gives no fact), `until` when the cache goes
  cold, and `estimated` whether that rests on a lifetime no request named. `until`
  changes only when the session made a new request: a value within a second of the one
  last published for the launch and session is that one.
* `activity`: the session's latest message, through sessions' `find` and `window`, the
  window read again only when the transcript's size or modification time changed since
  the last pass. It is read for a harness with a prompt cache (`catalog.traits`), in
  the root its cache reads (`transcripts_root`), and for each of `ACTIVITY_HARNESSES`,
  which have none, in sessions' own roots; a launch of those three is read for its
  `activity` alone. `at` is when it was written, `by` is `you` for a message the person at
  the prompt sent and `agent` for the model's own, and `text` its first line.
* `waits` and `covered` (`read_waits`), with turns, only while the launch's
  own turn is closed. The session is found as an act finds it (`target.find`), but slots is never
  asked. `waits` counts its live subagents as keep-warm counts them (`keepwarm.signal_of`);
  with none, and comms installed, the agents its comms name directs that work; with
  neither, the open holds of its chain. The pass
  joins where keep-warm's ask would (`keepwarm.joins`): unless a live subagent's case is
  under its cap, so with the subagent case spent the directed agents still count toward
  `covered`. It reads them as
  `waits.directed` does, through the pass: comms' `owner`, one `roster` for the
  pass, `session_of` for each directed agent, then turns' facts of that agent's session.
  Each comms read may take `COMMS_TIMEOUT_S`, and once one finds the daemon down the pass
  asks comms nothing more. A join that raised, or one through a comms that is installed
  and does not load, counts no agents (only open holds, if any, are waited on), and one that met the deadline leaves the launch
  unpublished in this pass. `covered` is `keepwarm.would_nudge` over what the pass read,
  the directed join included, and is false without cache. Neither read writes anything.

After its reads a launch's worker sets `next_keep_alive_at` (`next_keep_alive`): when
`covered` is true and `cache.until` is set, the moment keep-warm's window opens on that
expiry, `cache.until` less `keepwarm.OPEN_S` (`keepwarm.window_opens`), written as `until`
is; else null. Keep-warm's first ask at or after it nudges, so a time already past means
the nudge goes at the next ask. It reads nothing of its own: it moves only when `until` or
`covered` does.

No fact holds the time it was read, so a pass over sessions that did nothing gives the
same facts as the last one, and the topic publishes nothing.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from collections.abc import Awaitable, Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Any, NamedTuple

from moxi import aio, config, modules

from . import api, catalog, first, keepwarm, live, recycle, settings, store, target, waits
from .waits import COMMS_TIMEOUT_S, Late

#: Seconds after a pass ended before the next, when the set of running launches and
#: their session ids did not change before then.
JOIN_EVERY = 15.0
#: The most launches a pass reads, newest first.
JOIN_MAX = 24
#: The threads a pass reads on.
JOIN_THREADS = 4
#: Seconds after a pass has taken its launches and loaded the modules it reads
#: through, after which its workers make no new call.
JOIN_BUDGET_S = 8.0
#: Seconds a launch keeps the facts last read for it when a pass did not finish its read.
JOIN_KEEP_S = 45.0
#: The bytes the activity read takes from the end of a transcript at most.
ACTIVITY_LIMIT = 256 * 1024
#: The characters of a message's first line `activity.text` keeps.
ACTIVITY_TEXT_CHARS = 200
#: Seconds within which a newly read `until` is the one last published.
UNTIL_SAME_S = 1.0
#: The cache kinds a launch's `cache` fact is given for.
CACHE_KINDS = ("warm", "cold")
#: The cache clock field and value that mean each cached harness's lifetime is estimated.
CACHE_ESTIMATES: dict[str, tuple[str, str]] = {
    "claude": ("ttl_source", "config"),
    "codex": ("basis", "measured"),
    "opencode": ("basis", "measured"),
    "pi": ("ttl_source", "default"),
}
#: How sessions finds each cached harness's transcript root. None tells sessions to
#: search its configured and known roots; `host` takes the database the live host
#: reports (`recycle.host_report`), else None.
TRANSCRIPT_ROOTS: dict[str, str | None] = {
    "claude": "projects_root",
    "codex": "sessions",
    "opencode": "host",
    "pi": None,
}

#: The harnesses with no prompt cache whose transcripts sessions reads, so whose latest
#: message the activity read gives all the same, finding them in sessions' own roots.
ACTIVITY_HARNESSES = (
    "antigravity",
    "grok",
    "muse",
)

log = logging.getLogger("moxi.launcher.page")

_logged: set[type] = set()
_logged_lock = threading.Lock()


def _log_once(err: BaseException, what: str) -> None:
    with _logged_lock:
        first = type(err) not in _logged
        _logged.add(type(err))
    if first:
        log.error("%s (%s)", what, type(err).__name__, exc_info=err)


@dataclass(frozen=True)
class Launch:
    """One launch a pass reads: `api.running`'s value and the launch's row."""

    running: api.Running
    row: store.LaunchRow

    @property
    def request_id(self) -> str:
        return self.running.request_id

    @property
    def session_id(self) -> str | None:
        return self.running.session_id


@dataclass(frozen=True)
class Kept:
    """The facts last read for a launch: the session id they were read for, the facts (the
    keys of `pagehandlers.UNJOINED` that were read), and when, on the joiner's clock."""

    session_id: str | None
    facts: Mapping[str, Any]
    read_at: float


def cache_api() -> Any | None:
    """cache's interface 1, or None when cache is not installed or does not load."""
    return _optional("cache", 1)


def sessions_api() -> Any | None:
    """sessions' interface 2, or None when sessions is not installed or does not load."""
    return _optional("sessions", 2)


def comms_api() -> Any | None:
    """comms' interface 2; None when comms is not installed, `waits.UNLOADED` when it is
    installed and does not load, so a join through it reads as one that raised."""
    if not modules.available("comms"):
        return None
    found = modules.load("comms", interface=2)
    return found.api if found.ok else waits.UNLOADED


def cache_tick_s() -> float | None:
    """The cache watcher's tick, `watch.tick_s` in cache's settings; None when cache is not
    installed or its settings can't be read."""
    if not modules.available("cache"):
        return None
    found = modules.load("cache", interface=1)
    if not found.ok:
        return None
    tick = config.load("cache", config.schema_for(found))["watch.tick_s"]
    return float(tick) if isinstance(tick, (int, float)) else None


def _optional(name: str, interface: int) -> Any | None:
    if not modules.available(name):
        return None
    found = modules.load(name, interface=interface)
    return found.api if found.ok else None


def take(limit: int) -> list[Launch]:
    """The newest `limit` live launches, each with its row as `store.get` gives it, read
    anew as `api.running` reads them (`live.looked`), each row read once; `[]` with no
    launch log."""
    with store.reading() as conn:
        if conn is None:
            return []
        found = live.looked(conn, limit=limit)
    return [Launch(running, replace(row, newest_session_id=None))
            for running, (row, _) in zip(api._running_of(found), found)]


class Pass(waits.Reads):
    """What one pass's workers share: the `waits.Reads` that bounds every call they make,
    with the pass's deadline on the joiner's clock, and besides it the APIs of the modules
    it reads (None for one not installed), the environment the reads resolve roots in, and
    the joiner whose memory the reads consult.

    It also holds what one pass reads once for every launch (`shared`), the clock each
    launch's cache read gave (`clocks`, by request id, with the time it was read at), and
    whether comms' daemon was found down, after which the pass asks comms nothing more."""

    def __init__(self, joiner: Joiner, *, deadline: float, cache: Any | None,
                 sessions: Any | None, env: Mapping[str, str], turns: Any | None = None,
                 comms: Any | None = None):
        super().__init__(deadline=deadline, clock=joiner.clock, comms=comms, turns=turns)
        self.joiner = joiner
        self.cache = cache
        self.sessions = sessions
        self.env = env
        self.clocks: dict[str, tuple[Any, float]] = {}


# -- the reads --------------------------------------------------------------------------------


def _iso(epoch: float, *, whole: bool = False) -> str:
    moment = datetime.fromtimestamp(epoch, timezone.utc)
    return moment.isoformat(timespec="seconds" if whole else "milliseconds").replace(
        "+00:00", "Z")


def _epoch(iso: str) -> float:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


def cache_fact(harness: str, clock: Any, now: float,
               kept: float | None = None) -> dict[str, Any] | None:
    """The `cache` fact of a cache read made at `now` (epoch seconds), or None for a kind
    but `warm` or `cold`, or a harness whose `catalog.traits` disable cache reads. `until` is
    `now − age + lifetime` to the nearest second, or `kept` (the `until` last published,
    epoch seconds) when within `UNTIL_SAME_S` of it; None for a cold cache with no
    lifetime. `estimated` is decided from the harness's cache clock source."""
    if (clock is None or clock.kind not in CACHE_KINDS
            or not catalog.traits(harness).cache):
        return None
    until = None
    if clock.ttl_s is not None and clock.age_s is not None:
        raw = now - clock.age_s + clock.ttl_s
        until = kept if kept is not None and abs(raw - kept) <= UNTIL_SAME_S else round(raw)
    field, value = (CACHE_ESTIMATES[harness] if harness in catalog.HARNESSES
                    else ("ttl_source", "config"))
    estimated = getattr(clock, field) == value
    return {"state": clock.kind, "until": None if until is None else _iso(until, whole=True),
            "estimated": estimated}


def read_cache(each: Pass, launch: Launch) -> dict[str, Any]:
    """`cache`, from cache's read of the session's clock."""
    if not catalog.traits(launch.row.harness).cache or each.cache is None:
        return {}
    drift = None
    if launch.row.harness == "codex":
        drift = each.shared("drift", lambda: each.call(recycle.drift_store, each.cache,
                                                       launch.row))
    now = time.time()
    clock = each.call(recycle.cache_read, each.cache, launch.row, launch.session_id,
                      each.env, now=now, store=drift)
    each.clocks[launch.request_id] = (clock, now)
    kept = each.joiner.until_of(launch.request_id, launch.session_id)
    return {"cache": cache_fact(launch.row.harness, clock, now, kept)}


def _first_line(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return line.strip()[:ACTIVITY_TEXT_CHARS]
    return ""


def activity_of(records: Any) -> dict[str, Any] | None:
    """The `activity` fact of a window's records, oldest first: the newest message that is
    not reasoning, holds text, has a readable time and is the user's or the assistant's;
    None when there is none."""
    for record in reversed(tuple(records)):
        if getattr(record, "kind", None) != "message" or record.reasoning:
            continue
        if record.role not in ("user", "assistant") or not record.text.strip():
            continue
        if isinstance(record.time, bool) or not isinstance(record.time, (int, float)):
            continue
        if record.role == "assistant":
            by = "agent"
        else:
            by = "you" if record.injected is False else None
        return {"at": _iso(record.time), "by": by, "text": _first_line(record.text)}
    return None


def transcripts_root(sessions: Any, row: store.LaunchRow,
                     env: Mapping[str, str], *, session_id: str | None = None) -> Any | None:
    """The root a launch's transcripts are under, as cache reads it for the same row:
    for Claude, sessions' projects root over the row's recorded `CLAUDE_CONFIG_DIR` (None,
    sessions' own root, when it recorded none); for Codex, its sessions directory; for
    OpenCode, the database turns' live host of `session_id` reports (None, sessions' own
    rule, with no `session_id`, no live host or no report); for Pi, None so sessions
    searches its configured and known roots. A harness whose `catalog.traits` disable
    cache reads has no transcript root."""
    if not catalog.traits(row.harness).cache:
        return None
    root_kind = (TRANSCRIPT_ROOTS[row.harness] if row.harness in catalog.HARNESSES
                 else "projects_root")
    if root_kind == "sessions":
        return recycle.codex_sessions(row, env)
    if root_kind == "projects_root":
        return recycle.claude_projects(sessions, row)
    if root_kind == "host":
        if session_id is None:
            return None
        return recycle.host_report(session_id).get("cache_source")
    assert root_kind is None
    return None


def reads_activity(harness: object) -> bool:
    """Whether the activity read reads a `harness` launch: one with a prompt cache
    (`catalog.traits`), or one of `ACTIVITY_HARNESSES`."""
    return catalog.traits(harness).cache or harness in ACTIVITY_HARNESSES


def _file_stamp(info: os.stat_result) -> tuple[int, ...]:
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _transcript_stamp(path: str, harness: str) -> tuple:
    """The transcript's file stamp, including OpenCode's uncheckpointed writes."""
    wal = None
    if harness == "opencode":
        try:
            wal = _file_stamp(os.stat(f"{path}-wal"))
        except FileNotFoundError:
            pass
    return (path, _file_stamp(os.stat(path)), wal)


def read_activity(each: Pass, launch: Launch) -> dict[str, Any]:
    """`activity`, from the newest turn of the session's transcript: under the root a
    cached harness's cache reads (`transcripts_root`), else in sessions' own roots.
    Nothing for a harness the read doesn't read (`reads_activity`), or without
    sessions."""
    harness = launch.row.harness
    if not reads_activity(harness) or each.sessions is None:
        return {}
    root = (transcripts_root(each.sessions, launch.row, each.env,
                             session_id=launch.session_id)
            if catalog.traits(harness).cache else None)
    found = each.call(each.sessions.find, launch.row.harness, launch.session_id, root=root)
    source = next((hit.source for hit in found.hits if not hit.compressed), None)
    if source is None:
        return {"activity": None}
    stamp = each.call(_transcript_stamp, str(source.path), harness)
    key = (launch.request_id, launch.session_id)
    last = each.joiner.windows.get(key)
    if last is not None and last[0] == stamp:
        return {"activity": last[1]}
    window = each.call(each.sessions.window, source, turns=1, limit=ACTIVITY_LIMIT)
    fact = activity_of(window.records)
    each.joiner.windows[key] = (stamp, fact)
    return {"activity": fact}


class TranscriptFacts(NamedTuple):
    """The time of the newest message and any title typed in the last turn."""

    last_at: str | None = None
    typed_name: str | None = None


#: The most newest-turn facts kept, by launch and session id.
LAST_AT_KEPT = 4096
_last_ats: dict[tuple[str, str], tuple[tuple, TranscriptFacts]] = {}
_last_ats_lock = threading.Lock()


def transcript_facts(sessions: Any | None, row: store.LaunchRow, session_id: str | None,
                     env: Mapping[str, str]) -> TranscriptFacts:
    """The last turn as `read_activity` finds it, with any custom title in those same
    records. Reads at most `ACTIVITY_LIMIT` bytes of a file and one turn of SQLite,
    and reuses the facts while the transcript stamp stands. Never raises."""
    if sessions is None or not session_id or not reads_activity(row.harness):
        return TranscriptFacts()
    try:
        root = (transcripts_root(sessions, row, env, session_id=session_id)
                if catalog.traits(row.harness).cache else None)
        found = sessions.find(row.harness, session_id, root=root)
        source = next((hit.source for hit in found.hits if not hit.compressed), None)
        if source is None:
            return TranscriptFacts()
        stamp = _transcript_stamp(str(source.path), row.harness)
        key = (row.request_id, session_id)
        with _last_ats_lock:
            last = _last_ats.get(key)
        if last is not None and last[0] == stamp:
            return last[1]
        window = sessions.window(source, turns=1, limit=ACTIVITY_LIMIT)
        fact = activity_of(window.records)
        name = None
        for record in reversed(window.records):
            if getattr(record, "marker", None) == "title" and record.fields.get("source") == "custom":
                title = record.fields.get("title")
                if isinstance(title, str) and title:
                    name = title
                    break
        latest = TranscriptFacts(None if fact is None else fact["at"], name)
        with _last_ats_lock:
            _last_ats.pop(key, None)
            _last_ats[key] = (stamp, latest)
            while len(_last_ats) > LAST_AT_KEPT:
                del _last_ats[next(iter(_last_ats))]
        return latest
    except Exception as exc:
        _log_once(exc, f"reading the last activity of session {session_id} failed")
        return TranscriptFacts()


def last_at(sessions: Any | None, row: store.LaunchRow, session_id: str | None,
            env: Mapping[str, str]) -> str | None:
    """The latest message time as `transcript_facts` reads it."""
    return transcript_facts(sessions, row, session_id, env).last_at


def read_waits(each: Pass, launch: Launch) -> dict[str, Any]:
    """`waits` and `covered`, while the launch's own turn is closed: the
    session found as an act finds it but without asking slots, its facts, then its live
    subagents counted as keep-warm counts them, else the agents it directs that work
    (`waits.directed`), else its chain's open holds; and whether keep-warm's next ask
    would nudge it (`keepwarm.would_nudge`). Nothing without turns; no `waits` and
    `covered` false for a session not found live, or whose turn is open."""
    if each.turns is None:
        return {}
    with each.call(store.reading) as conn:
        if conn is None:
            return {}
        try:
            found = each.call(target.find, launch.session_id, conn=conn, turns=each.turns,
                              slot=False)
        except catalog.Refused:
            return {"waits": None, **UNCOVERED}
        try:
            if not found.live or found.session is None:
                return {"waits": None, **UNCOVERED}
            return _waits_and_cover(each, launch, conn, found)
        finally:
            found.close()


def _waits_and_cover(each: Pass, launch: Launch, conn: Any, found: Any) -> dict[str, Any]:
    session = found.session
    sid = found.session_id or launch.session_id
    facts = each.call(session.facts)
    if getattr(facts, "turn_open", None) is not False:
        return {"waits": None, **UNCOVERED}
    try:
        listed = each.call(session.agents)
    except Late:
        raise
    except Exception:  # noqa: BLE001  (an unread list counts no subagent)
        listed = None
    number = getattr(facts, "turn_number", None)
    nudges = each.call(keepwarm.run_of_nudges, conn, found.row.request_id,
                       getattr(facts, "session_id", None) or sid, number)
    now_sid = getattr(facts, "session_id", None) or sid
    signal = each.call(keepwarm.signal_now, conn, found.row, listed, nudges, sid=now_sid)
    joined = None
    if each.comms is not None and keepwarm.joins(
            signal, has_room=_subagent_room(each, conn, found.row, now_sid, nudges)):
        joined = waits.directed(each, sid)
        if joined.late:
            raise Late()
    fact = None
    if signal.agents:
        fact = {"kind": "subagents", "count": len(signal.agents)}
    elif joined is not None and not joined.raised and joined.names:
        fact = {"kind": "agents", "count": len(joined.names)}
    elif signal.holds:
        fact = {"kind": "holds", "count": len(signal.holds)}
    return {"waits": fact, **_covered(each, launch, conn, found, sid, facts, listed,
                                      joined)}


def _subagent_room(each: Pass, conn: Any, row: Any, sid: str, nudges: Any) -> bool:
    """`keepwarm.subagent_room` read through the pass, so Home's row joins exactly where
    the ask would; settings that can't be read are no room, and the join is made."""
    try:
        current = each.shared("settings", lambda: each.call(settings.current))
    except Late:
        raise
    except Exception:  # noqa: BLE001  (read more rather than less)
        return False
    return keepwarm.subagent_room(conn, row, sid, nudges, current)


#: `covered` where keep-warm's next ask would not nudge.
UNCOVERED: Mapping[str, Any] = MappingProxyType({"covered": False})


def proc_gone(job: str) -> bool:
    """Whether a run's job is gone, asking slots nothing: `job.gone` for a process job,
    False for any other, so an open run slots runs reads as open."""
    from . import job as jobs

    return job.startswith("proc:") and jobs.gone(job)


def _covered(each: Pass, launch: Launch, conn: Any, found: Any, sid: str, facts: Any,
             listed: Any | None, joined: waits.Directed | None) -> dict[str, Any]:
    """`covered`, `keepwarm.would_nudge` over what the pass read. `joined` is the
    directed join the pass read for `waits`, None when it was not made."""
    read = each.clocks.get(launch.request_id)
    if each.cache is None or read is None:
        return dict(UNCOVERED)
    clock, now = read
    try:
        current = each.shared("settings", lambda: each.call(settings.current))
        records = each.shared("records", lambda: each.call(each.cache.clock_records))
        tick_s = each.shared("tick", lambda: each.call(cache_tick_s))
    except Late:
        raise
    except Exception:  # noqa: BLE001  (a step that could not be read is not passed)
        return dict(UNCOVERED)
    reads = (conn, found.row, sid, clock, facts, listed, current, records)
    options = {"gone": proc_gone, "now": now, "tick_s": tick_s, "directed": joined}
    if each.call(keepwarm.would_nudge, *reads, **options):
        return {"covered": True}
    return dict(UNCOVERED)


#: A launch's reads, in the order a worker makes them. Each takes the pass and the launch
#: and returns the facts it read, a key of `pagehandlers.UNJOINED` each; every call it
#: makes goes through `Pass.call`. A read that raises (but `Late`) gives nothing for this
#: pass and the worker goes on to the next.
READS: tuple[Callable[[Pass, Launch], Mapping[str, Any]], ...] = (
    read_cache, read_activity, read_waits)


def next_keep_alive(facts: Mapping[str, Any]) -> str | None:
    """The `next_keep_alive_at` of a launch's facts: when `covered` is true and its cache
    has an `until`, that time less `keepwarm.OPEN_S`, in whole seconds with `Z`; else
    None."""
    cache = facts.get("cache")
    until = cache.get("until") if isinstance(cache, Mapping) else None
    if facts.get("covered") is not True or until is None:
        return None
    return _iso(keepwarm.window_opens(_epoch(until)), whole=True)


def work(each: Pass, launch: Launch) -> dict[str, Any]:
    """One launch's facts: every read of `READS`, in order, then `next_keep_alive_at` from
    what they read. Raises `Late` when a read asks for a call past the deadline. A launch
    with no session id has no fact; one whose `catalog.traits` allow neither cache nor
    turns reads has none either, but for its `activity` when the activity read reads its
    harness (`reads_activity`)."""
    facts: dict[str, Any] = {}
    traits = catalog.traits(launch.row.harness)
    reads = READS
    if launch.session_id is None:
        return facts
    if (not traits.cache
            and catalog.turns_by(launch.row.harness, launch.row.target) == "none"):
        if not reads_activity(launch.row.harness):
            return facts
        reads = (read_activity,)
    for read in reads:
        try:
            facts.update(read(each, launch))
        except Late:
            raise
        except Exception as exc:
            _log_once(exc, f"reading a running launch's {read.__name__} failed")
    facts["next_keep_alive_at"] = next_keep_alive(facts)
    return facts


class Joiner:
    """The facts kept for each running launch, and the passes that read them.

    `clock` is the monotonic clock deadlines and keeps are measured on. `kept` maps a
    request id to its `Kept`; `windows` maps `(request id, session id)` to the transcript's
    `(path, size, mtime)` at its last activity read and the fact read then. `passes`
    counts the passes started."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self.kept: dict[str, Kept] = {}
        self.windows: dict[tuple[str, str | None], tuple[tuple, Any]] = {}
        self._untils: dict[tuple[str, str | None], float] = {}
        self.passes = 0

    def joined(self) -> dict[str, dict[str, Any]]:
        """The facts to lay over each running launch, by request id, with its session id
        under `session_id`: those read less than `JOIN_KEEP_S` seconds ago."""
        now = self.clock()
        return {request_id: {**kept.facts, "session_id": kept.session_id}
                for request_id, kept in self.kept.items()
                if now - kept.read_at < JOIN_KEEP_S}

    def until_of(self, request_id: str, session_id: str | None) -> float | None:
        """The `until` last published for a launch's session, epoch seconds, or None."""
        return self._untils.get((request_id, session_id))

    async def run(self, publish: Callable[[], Awaitable[Any]]) -> None:
        """One pass. Awaits `publish` once the finished facts are kept, at the deadline
        at the latest, and returns when every worker thread has ended."""
        self.passes += 1
        launches, cache, sessions, turns, comms = await aio.offload(_prepared)
        deadline = self.clock() + JOIN_BUDGET_S
        each = Pass(self, deadline=deadline, cache=cache, sessions=sessions,
                    env=dict(os.environ), turns=turns, comms=comms)
        pool = ThreadPoolExecutor(max_workers=JOIN_THREADS,
                                  thread_name_prefix="launcher join")
        try:
            futures = {asyncio.wrap_future(pool.submit(work, each, launch)): launch
                       for launch in launches}
            pending: set[asyncio.Future[Any]] = set(futures)
            finished: dict[str, dict[str, Any]] = {}
            if futures:
                done, pending = await asyncio.wait(
                    futures, timeout=max(0.0, deadline - self.clock()))
                for future in done:
                    if future.exception() is None:
                        finished[futures[future].request_id] = future.result()
                    elif not isinstance(future.exception(), Late):
                        _log_once(future.exception(), "a running launch's read failed")
            self._keep(launches, finished)
            await publish()
            if pending:
                await asyncio.wait(pending)
                for future in pending:
                    if future.exception() is not None and not isinstance(
                            future.exception(), Late):
                        _log_once(future.exception(), "a running launch's read failed")
        finally:
            await aio.offload(pool.shutdown)
        self._forget(launches)

    def _keep(self, launches: list[Launch], finished: Mapping[str, dict[str, Any]]) -> None:
        now = self.clock()
        kept: dict[str, Kept] = {}
        for launch in launches:
            facts = finished.get(launch.request_id)
            if facts is not None:
                kept[launch.request_id] = Kept(launch.session_id, facts, now)
                cache = facts.get("cache")
                if cache is not None and cache.get("until") is not None:
                    self._untils[(launch.request_id, launch.session_id)] = _epoch(
                        cache["until"])
                continue
            last = self.kept.get(launch.request_id)
            if (last is not None and last.session_id == launch.session_id
                    and now - last.read_at < JOIN_KEEP_S):
                kept[launch.request_id] = last
        self.kept = kept

    def _forget(self, launches: list[Launch]) -> None:
        keys = {(launch.request_id, launch.session_id) for launch in launches}
        self._untils = {key: value for key, value in self._untils.items() if key in keys}
        self.windows = {key: value for key, value in self.windows.items() if key in keys}


def _prepared() -> tuple[list[Launch], Any | None, Any | None, Any | None, Any | None]:
    return (take(JOIN_MAX), cache_api(), sessions_api(), first.turns_api(quiet=True),
            comms_api())


__all__ = ["ACTIVITY_HARNESSES", "ACTIVITY_LIMIT", "ACTIVITY_TEXT_CHARS", "CACHE_KINDS",
           "COMMS_TIMEOUT_S", "JOIN_BUDGET_S", "JOIN_EVERY", "JOIN_KEEP_S", "JOIN_MAX",
           "JOIN_THREADS", "LAST_AT_KEPT", "READS", "UNCOVERED", "UNTIL_SAME_S", "Joiner", "Kept", "Late",
           "Launch", "Pass", "activity_of", "cache_api", "cache_fact", "cache_tick_s",
           "comms_api", "last_at", "next_keep_alive", "proc_gone", "read_activity", "read_cache",
           "read_waits", "reads_activity", "sessions_api", "take", "transcripts_root",
           "work"]
