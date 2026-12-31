"""What `moxi memory status` shows: the index, its reads, a rebuild, and the session table.

`status()` never raises for a missing or unreadable index: it says so in `index`, with
the reason, and still reports what it can read without the index (a running rebuild, the
session table). Like a search, it only reads, and never takes the writer lock.

The backlog is the sources that changed since the last walk of their harness, found by
listing each harness root through sessions (one stat per file, no file read) and
comparing each source's reuse keys with those the index stored. A source the next walk
will look at and leave out (a subagent while `index.include_subagents` is off, an imported
thread) may be counted until that walk has run. The backlog counts the live roots and
chat's upload root. Archive folders have their own status.

`roots` is each folder of each harness as the last run found it (`moxi_memory.roots`),
read from the index, with each one's `in_config` said against sessions' config as it is
now. Nothing here tests a folder.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field

from . import index
from .search import STATE, Filling, OldSessions, filling, old_session_scope

#: `Status.index` for an index that was read, one that isn't there, and one that can't
#: be read.
OK = "ok"
MISSING = "missing"
UNREADABLE = "unreadable"
#: The name a session with no launch kind is counted under.
NO_KIND = "none"
#: What `moxi memory status` and `moxi doctor memory` say of a generation made before
#: memory kept delivered messages.
DELIVERED_BEHIND = ("the index was made before memory kept delivered messages (a "
                    "plugin's such as comms mail, a channel's, a peer's, a coordinator's "
                    "or a background task's), so it holds none for the sessions it had "
                    "read; run `moxi memory reindex` once to add them")


@dataclass
class Status:
    """memory's state as one read sees it.

    - `index`: `ok`, `missing` or `unreadable`, with `reason` for the last two;
      `generation` the generation read.
    - `rows`: rows per tier and harness: `{"1": {harness: n}, "2": {...},
      "subagents": {...}}`.
    - `sources_read`: sources the index has read; `sources_not_read`: compressed Codex
      rollouts whose thread has no rows, which sessions can't read.
    - `last_ingest`: the time a source was last read; `last_walk`: each harness's last
      catch-up walk.
    - `backlog`: sources changed since the last walk, by harness (0 for a harness with
      no root on this machine, None for one whose root couldn't be listed; None as a
      whole when no config could be read).
    - `first_read`: whether the first full read has finished; `filling`: how far it is
      while it hasn't.
    - `old_sessions`: the switch, cutoff and any first read needed for the configured
      scope. JSON includes the number of earlier sessions still searchable if counted.
    - `rebuilding`: the start time of a running rebuild (0.0 before it wrote its time),
      and `rebuild_pid` the process id it wrote, for information only.
    - `waiting`: the request waiting for the writer lock (`{"kind", "asked_at"}`, kind
      `walk`, `all`, `rebuild` or `relabel`), or None.
    - `tokenizer`: the generation's tokenizer.
    - `keeps_delivered`: whether the generation's rows were made under the rule that
      keeps delivered messages (`index.keeps_delivered`); false for one made before it,
      which holds none for the sessions it read until `moxi memory reindex`; None with
      no index read.
    - `prompt_note`: its configured scope and the last seven days' note, partial,
      fallback-reason and median elapsed counts.
    - `sessions`: the session table's rows (`total`), by launch kind (`none` for no
      kind), and by whether they have an identity (`with_identity`,
      `without_identity`). `sessions_unreadable`: why memory's state store, which holds
      the table, can't be read, or None; the index's own state is apart from it.
    - `dropped`: how many sessions the last rebuild dropped; `kept`: how many it kept
      without reading them, from a folder that didn't answer it or a compressed
      rollout, or, after a version rebuild (`moxi_memory.ingest`), how many it kept
      anything of from a source it couldn't read to its end; `rebuilt`: when it
      started.
    - `roots`: per harness, each folder's record as the last run left it
      (`moxi_memory.roots.Root.to_json`), `in_config` as sessions' config is now.
    - `imported_from`: the export folder `moxi memory import` built the generation from,
      or None for one built from transcripts.

    Times are seconds since the epoch.
    """

    index: str = OK
    reason: str | None = None
    generation: int | None = None
    rows: dict[str, dict[str, int]] = field(default_factory=dict)
    sources_read: int = 0
    sources_not_read: int = 0
    last_ingest: float | None = None
    last_walk: dict[str, float] = field(default_factory=dict)
    backlog: dict[str, int | None] | None = None
    first_read: bool = False
    filling: Filling | None = None
    rebuilding: float | None = None
    rebuild_pid: int | None = None
    waiting: dict[str, object] | None = None
    tokenizer: str | None = None
    keeps_delivered: bool | None = None
    prompt_note: dict[str, object] = field(default_factory=dict)
    sessions: dict[str, object] = field(default_factory=dict)
    sessions_unreadable: str | None = None
    dropped: int | None = None
    kept: int | None = None
    rebuilt: float | None = None
    roots: dict[str, list[dict[str, object]]] = field(default_factory=dict)
    imported_from: str | None = None
    old_sessions: OldSessions = OldSessions()
    _old_session_fill: Filling | None = field(default_factory=lambda: Filling(0, None))
    _old_session_kept: int | None = None
    _removal: str | None = None

    def old_session_detail(self) -> str:
        return old_session_detail(self.old_sessions, self._old_session_fill,
                                  self._removal, index_state=self.index)

    def to_json(self) -> dict[str, object]:
        """The status as plain JSON values. `rebuilding` is written `rebuild_started_at`,
        a name that says it holds a time, and `filling`'s count of sources read is
        `sources_read`, as at the top level."""
        out = dict(self.__dict__)
        out["rebuild_started_at"] = out.pop("rebuilding")
        out["filling"] = (None if self.filling is None else
                          {"sources_read": self.filling.read, "listed": self.filling.listed})
        out["old_sessions"] = self.old_sessions.to_json(out.pop("_old_session_fill"))
        out["old_sessions"]["kept"] = out.pop("_old_session_kept")
        out.pop("_removal")
        return out


def removal_detail(scope: OldSessions, running: index.Rebuilding | None, env=None) -> str | None:
    """The removal in progress or the one still requested, if any."""
    from . import old_sessions, state

    if scope.is_on is not False or scope.imported_from is not None:
        return None
    removal = state.peek_removal_times(env)
    if removal is None:
        return None
    _, tried_at = removal
    if running is not None:
        if running.started is not None and tried_at is not None and tried_at >= running.started:
            return "being taken out now"
        return "removal requested, rebuild running"
    if tried_at is not None:
        return f"removal still pending. Run {old_sessions.REMOVE_LINE} to retry"
    return "to be taken out at the next read"


def old_session_detail(scope: OldSessions, fill: Filling | None, removal: str | None, *,
                       index_state: str = OK) -> str:
    """The one line about old sessions in status and the doctor."""
    from .clock import show

    if removal is not None:
        return removal
    if scope.is_on is False:
        if scope.imported_from is not None:
            return "off in config (using an imported index)"
        if scope.before is not None:
            return f"off (from before {show(scope.before)})"
        return "off"
    if scope.is_on is None:
        return "unknown (memory's config can't be read)"
    if index_state == UNREADABLE:
        return "unknown (the index can't be read)"
    if fill is None:
        return "read"
    if fill.restarting:
        return "still to read the sessions left out earlier"
    detail = fill.detail()
    if detail:
        return f"not finished, {detail}"
    if fill.read:
        noun = "source" if fill.read == 1 else "sources"
        return f"not finished, {fill.read} {noun} read so far"
    return "not finished" if fill.has_retained else "not read yet"


def _number(value: str | None, kind=float):
    try:
        return None if value is None else kind(value)
    except ValueError:
        return None


def _rows(conn) -> dict[str, dict[str, int]]:
    tiers: dict[str, dict[str, int]] = {"1": {}, "2": {}, "subagents": {}}
    for harness, sub, n in conn.execute(
            "SELECT harness, agent_id IS NOT NULL, count(*) FROM rows "
            "GROUP BY harness, agent_id IS NOT NULL"):
        tiers["subagents" if sub else "1"][harness] = n
    for harness, n in conn.execute("SELECT harness, count(*) FROM tails GROUP BY harness"):
        tiers["2"][harness] = n
    return tiers


def _sessions_alone(out: Status, env) -> None:
    """The session table's counts with no index to attach it to, into `out`."""
    import sqlite3

    from moxi import store

    from . import state

    where = state.path(env)
    try:
        conn = store.connect(where, create=False, timeout_s=0.25)
    except store.StoreError:
        return
    except sqlite3.Error as exc:
        out.sessions_unreadable = f"{where}: {exc}"
        return
    try:
        conn.execute("PRAGMA query_only = 1")
        out.sessions = _sessions_of(conn, "main")
        out.prompt_note = _prompt_notes_of(conn, "main", out.prompt_note)
    except sqlite3.Error as exc:
        out.sessions_unreadable = f"{where}: {exc}"
    finally:
        conn.close()


def _sessions_of(conn, schema: str) -> dict[str, object]:
    """The session table's counts, read from `schema` on `conn`; empty when the table
    isn't there yet."""
    if conn.execute(f"SELECT 1 FROM {schema}.sqlite_master WHERE type = 'table' "
                    "AND name = 'sessions'").fetchone() is None:
        return {}
    kinds = {kind if kind is not None else NO_KIND: n for kind, n in conn.execute(
        f"SELECT kind, count(*) FROM {schema}.sessions GROUP BY kind")}
    with_id, total = conn.execute(
        f"SELECT count(identity), count(*) FROM {schema}.sessions").fetchone()
    return {"total": total, "by_kind": dict(sorted(kinds.items())),
            "with_identity": with_id, "without_identity": total - with_id}


def _prompt_note_scope(env) -> dict[str, object]:
    """The configured prompt-note scope, with empty seven-day counts."""
    from moxi.config import ConfigError

    from . import settings

    try:
        config = settings.read(env or None)
    except ConfigError:
        scope, identities = "unknown", 0
    else:
        identities = len(config["prompt_note.identities"])
        scope = "all" if config["prompt_note.enabled"] else (
            "identities" if identities else "off")
    return {"scope": scope, "identities": identities, "notes": 0, "partial": 0,
            "reminders": {}, "median_elapsed_ms": None}


def _prompt_notes_of(conn, schema: str, base: dict[str, object], *,
                     now: float | None = None) -> dict[str, object]:
    """`base` with the last seven days' prompt-note counts from `schema`."""
    import statistics
    import time

    out = dict(base)
    if conn.execute(f"SELECT 1 FROM {schema}.sqlite_master WHERE type = 'table' "
                    "AND name = 'prompt_notes'").fetchone() is None:
        return out
    since = (time.time() if now is None else now) - 7 * 86400
    rows = list(conn.execute(
        f"SELECT shown, why, elapsed_ms FROM {schema}.prompt_notes WHERE at >= ?",
        (since,)))
    out["notes"] = sum(shown == "note" for shown, _why, _elapsed_ms in rows)
    out["partial"] = sum(shown == "note" and why == "partial"
                         for shown, why, _elapsed_ms in rows)
    reminders: dict[str, int] = {}
    for shown, why, _elapsed_ms in rows:
        if shown == "reminder":
            reminders[why] = reminders.get(why, 0) + 1
    out["reminders"] = dict(sorted(reminders.items()))
    elapsed = [int(elapsed_ms) for _shown, _why, elapsed_ms in rows]
    out["median_elapsed_ms"] = None if not elapsed else statistics.median(elapsed)
    return out


def against_config(records):
    """`records` (harness to `roots.Root` list) with each one's `in_config` said
    against sessions' config now, plus a record for each archive folder the config names
    that no run has listed yet. A harness whose config can't be read is left as
    recorded. Asks sessions for its folders' names only; tests none."""
    from moxi_sessions import api

    from . import roots

    out = {}
    for harness, recs in records.items():
        try:
            known_roots = api.roots(harness)
            named = {str(hr.path) for hr in known_roots}
            if harness == "chat":
                # Before an upload, roots() omits the configured upload folder.
                named.add(str(api.root(harness)))
        except Exception:  # noqa: BLE001 - config that can't be read: as recorded
            out[harness] = list(recs)
            continue
        for rec in recs:
            rec.in_config = rec.path in named
        known = {r.path for r in recs}
        out[harness] = list(recs) + [roots.Root(str(hr.path), held_in=hr.held_in)
                                     for hr in known_roots
                                     if hr.held_in == "archive" and str(hr.path) not in known]
    return out


def left_out(harnesses, env: Mapping[str, str] | None = None) -> frozenset[str]:
    """Those of `harnesses` that setup, the doctor and the text of `moxi memory status`
    say nothing of: each harness whose files memory reads whole (`ingest.WHOLE_READ`)
    that has no live root on this machine and nothing in the index. A root that can't be
    looked at counts as there."""
    import sqlite3

    from . import ingest

    absent = [h for h in harnesses if h in ingest.WHOLE_READ and not has_root(h)]
    if not absent:
        return frozenset()
    try:
        with index.open_read(env) as reader:
            return frozenset(h for h in absent if not any(
                reader.conn.execute(f"SELECT 1 FROM {name} WHERE harness = ? LIMIT 1",
                                    (h,)).fetchone()
                for name in ("rows", "tails", "sources")))
    except (index.IndexMissing, index.IndexUnreadable):
        return frozenset(absent)
    except sqlite3.DatabaseError:       # what it holds can't be told
        return frozenset()


def has_root(harness: str) -> bool:
    """Whether the live root of `harness` is there, or can't be looked at. A sessions
    that doesn't know the harness has no root for it."""
    from moxi_sessions import api

    try:
        os.lstat(api.root(harness))
    except (FileNotFoundError, NotADirectoryError, ValueError):
        return False
    except Exception:  # noqa: BLE001 - a root that can't be named or looked at isn't absent
        return True
    return True


def backlog(conn, env: Mapping[str, str] | None = None) -> dict[str, int | None] | None:
    """Sources changed since the last walk, per harness in config `harnesses`: listed
    through sessions with `modified_since` the last walk, less those whose reuse keys
    the index already holds. 0 for a harness with no root on this machine; None for one
    whose root is there but couldn't be listed; None as a whole when memory's config
    can't be read."""
    from moxi.config import ConfigError

    from . import ingest, settings

    try:
        config = settings.read(env)
    except ConfigError:
        return None
    api = ingest._api()
    subagents = bool(config["index.include_subagents"])
    out: dict[str, int | None] = {}
    for harness in config["harnesses"]:
        if harness == "chat" and not ingest.reader_is_right(harness):
            out[harness] = 0
            continue
        last = _number(index.meta_get(conn, f"last_walk.{harness}"))
        try:
            listing = api.sources(harness, modified_since=last, heads=False)
        except Exception:  # noqa: BLE001 - a root that can't be listed is counted unknown
            listing = None
        if listing is None or not listing.ok:
            # no root at all: nothing to read, as a walk counts it; else not known
            absent = listing is not None and not os.path.lexists(listing.root)
            out[harness] = 0 if absent else None
            continue
        stored = dict(conn.execute("SELECT source, reuse FROM sources WHERE harness = ?",
                                   (harness,)))
        behind = 0
        for entry in listing:
            if entry.kind == "subagent" and not subagents:
                continue
            key = ingest.source_key(entry.source)
            if entry.compressed:
                behind += key not in stored
                continue
            reuse = ingest._reuse(entry)
            if reuse is None or stored.get(key) != reuse:
                behind += 1
        out[harness] = behind
    return out


def status(env: Mapping[str, str] | None = None, *, with_backlog: bool = True,
           with_old_count: bool = False) -> Status:
    """memory's state now. A missing or unreadable index is said in `index` and
    `reason`, not raised. `with_backlog=False` skips listing the harness roots.
    `with_old_count` counts earlier sessions still searchable while old sessions are off."""
    import sqlite3

    from moxi.config import ConfigError

    from . import ingest, old_sessions, roots

    out = Status(old_sessions=old_session_scope(env))
    out.prompt_note = _prompt_note_scope(env)
    running = index.rebuild_running(env)
    out._removal = removal_detail(out.old_sessions, running, env)
    if running is not None:
        out.rebuilding = running.started if running.started is not None else 0.0
        out.rebuild_pid = running.pid
    from . import state

    request, _ = state.peek(env)
    if request is not None:
        out.waiting = {"kind": request.kind, "asked_at": request.asked}
    try:
        reader = index.open_read(env)
    except index.IndexMissing as exc:
        out.index, out.reason = MISSING, str(exc)
        if with_old_count:
            out._old_session_kept = 0
        _sessions_alone(out, env)
        return out
    except index.IndexUnreadable as exc:
        out.index, out.reason = UNREADABLE, str(exc)
        _sessions_alone(out, env)
        return out
    with reader:
        conn = reader.conn
        out.generation = reader.generation
        try:
            meta = dict(conn.execute("SELECT key, value FROM meta"))
            out.rows = _rows(conn)
            out.sources_read = conn.execute(
                "SELECT count(*) FROM sources WHERE reuse IS NOT ?",
                (json.dumps(ingest.COMPRESSED),)).fetchone()[0]
            out.sources_not_read = ingest.not_read(conn)
            out.last_ingest = conn.execute("SELECT max(read) FROM sources").fetchone()[0]
            out.last_walk = {k.removeprefix("last_walk."): float(v) for k, v in meta.items()
                             if k.startswith("last_walk.") and _number(v) is not None}
            out.first_read = meta.get("first_read") == "1"
            out.tokenizer = meta.get("tokenizer")
            out.imported_from = meta.get("imported_from") or None
            out.keeps_delivered = meta.get(index.DELIVERED_KEY) == "1"
            out.dropped = _number(meta.get("dropped"), int)
            out.kept = _number(meta.get("kept"), int)
            records = roots.read_all(conn)
            if with_backlog:
                records = against_config(records)
            progress = filling(conn, scope=out.old_sessions, records=records)
            out._old_session_fill = progress
            out.filling = (filling(conn, records=records)
                           if progress is not None and progress.restarting else progress)
            out.roots = {h: [r.to_json() for r in recs] for h, recs in records.items()}
            out.rebuilt = _number(meta.get("rebuilt"))
            try:
                if reader.attach_state(STATE):
                    out.sessions = _sessions_of(conn, STATE)
                    out.prompt_note = _prompt_notes_of(conn, STATE, out.prompt_note)
            except sqlite3.DatabaseError as exc:
                from . import state

                out.sessions_unreadable = f"{state.path(env)}: {exc}"
            if with_backlog:
                out.backlog = backlog(conn, env)
            if with_old_count:
                before = out.old_sessions.before
                if before is not None:
                    try:
                        out._old_session_kept = old_sessions.count_kept(before, env, conn=conn)
                    except (index.IndexUnreadable, sqlite3.DatabaseError, OSError, ConfigError):
                        pass  # JSON leaves the count unknown if the files can't be checked.
                elif out.old_sessions.is_on:
                    out._old_session_kept = 0
        except sqlite3.DatabaseError as exc:
            out.index, out.reason = UNREADABLE, f"{reader.path}: {exc}"
    return out


__all__ = ["OK", "MISSING", "UNREADABLE", "NO_KIND", "Status", "against_config", "backlog",
           "has_root", "left_out", "status"]
