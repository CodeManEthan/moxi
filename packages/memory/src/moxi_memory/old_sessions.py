"""Old sessions: the switch that keeps them out of memory, and the moment that says
which they are.

**The switch** is config `ingest.old_sessions` (`KEY`), on by default and read at each use.
`moxi memory old-sessions enable` and `disable` set it, and so does setup on a no.

**The moment** is when memory was set up on this machine. It is kept in the state store
(`state.first_setup`), written once and never moved, so a rebuild, a deleted index and an
update keep it. On a machine where memory was in use before it kept the moment, it is the
time of the first setup or ingest child since.

**`settle()`** is the one place that writes the moment. Setup calls it, and so do every
ingest child before it records or reads anything and the commands that ask for a read or
turn the switch, so what they print is what the child will do. In one write transaction
on the state store it returns the moment if there is one, and otherwise:

- With no sign of an earlier memory, setup writes the moment. Any other caller writes
  nothing and gets None: setup hasn't run yet, so it reads nothing.
- With a sign, and the switch set in the person's config, the moment is written and the
  switch stays as it is.
- With a sign, and a read of old sessions that had begun, the moment is written and the
  switch stays on.
- With a sign and no such read, the switch is turned off in the config, then the moment is
  written: an update starts no read the person had not started.

A sign of an earlier memory is any of: the core has run memory's setup here, the state
store held a session when it gained the moment's table, or there is an index that no
import built. A read had begun when the index in use was ever listed for one (`listed.*`)
or read whole (`first_read`), or when a request or a rebuild is waiting, running or was
cut off. An import writes `first_read` itself, so on an imported index only a listing
counts. A damaged index file, one that holds no index, and one with the mark (below)
show no read.

An index that can't be read just now (its lock stayed held, SQLite is busy) or that a newer
memory wrote says nothing of a read, so nothing is settled from it. Nor is anything when the
switch can't be written, which comes before the moment. `settle()` raises then, and the next
call tries again.

**With the switch off** the ingest child reads as ever but for this: a line written before
the moment gives no row (`rows.Policy.not_before`; the text of `moxi_memory.rows` says how
a copied line and one with no time are judged), and folders are listed from the moment on.
What the index already holds stays, through a rebuild too: one that can't read the index in
use stops and leaves it, unless the file is damaged or holds no index (`why_it_stays`).
Turned off while a child reads old sessions (`watch`), it stops that child within a batch.

**Taking them out** is asked for by a note in the state store (`state.ask_removal`), and
the next rebuild with the switch off does it (`moxi_memory.ingest`, "Old sessions taken
out"). It reads the sessions since the moment again. Of a source it can't read it has only
the stored rows, and `is_surely_new` says which of those stay.

**The index's mark.** `meta` key `LEFT_OUT_KEY` holds the moment of a generation from which
a child left old lines out; a child with the switch off writes it before it reads anything
(`mark`). Under it a folder listed from the moment on counts as listed whole. A child that
finds the mark and the switch on clears, in one transaction, what says that a source or a
folder was read (`take_in_again`), so the walks after it read everything from the start.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from enum import Enum
from pathlib import Path
from typing import Any, NamedTuple

from . import index, rows, settings, state, table

#: The config key of the switch.
KEY = "ingest.old_sessions"
#: The `meta` key of a generation from which a child left old lines out: the moment.
LEFT_OUT_KEY = "left_out_before"
#: When the last walk that left the first read open finished.
FIRST_READ_PAUSE_KEY = "first_read_paused"
#: Who the config's history names when setup, or `settle` for it, turns the switch off.
BY = "moxi memory setup"
#: The commands that turn the switch.
ENABLE_LINE = "moxi memory old-sessions enable"
DISABLE_LINE = "moxi memory old-sessions disable"
#: The command that takes what was read of them out.
REMOVE_LINE = "moxi memory old-sessions remove"
#: The command that builds a new index.
REINDEX_LINE = "moxi memory reindex"
#: The command that updates memory.
UPDATE_LINE = "moxi install memory"


class IndexStays(Exception):
    """A rebuild with old sessions off can't read the index in use (`why`), so it leaves it
    as it is. With `is_newer` a newer memory wrote that index, and trying again gives the
    same; without it, it only can't be read now. Without `can_rebuild` no rebuild starts
    with old sessions on either, so none is named as the way out."""

    def __init__(self, why: str, *, is_newer: bool, can_rebuild: bool = True):
        self.is_newer = is_newer
        if not can_rebuild:
            super().__init__(why)
            return
        again = (f"Update memory: {UPDATE_LINE}. Or build" if is_newer else
                 "A rebuild works once it can be read again. If it never can, build")
        super().__init__(
            f"{why}. With old sessions off, a rebuild would lose what this index holds of "
            f"them, so it stays as it is. {again} it again from every transcript there is, "
            f"which loses each session whose transcript is gone: {ENABLE_LINE}, then "
            f"{REINDEX_LINE}")


class _Fault(Enum):
    """What is wrong with a generation in use that `index.open_read` couldn't read."""

    #: There is none, or its file is gone.
    GONE = "gone"
    #: Its file is damaged or holds no index.
    DAMAGED = "damaged"
    #: A newer memory wrote it.
    NEWER = "newer"
    #: Anything else: it is locked or busy, or can't be opened to tell.
    NOW = "now"


class _Index(NamedTuple):
    """What the index in use says of an earlier memory: whether one that no import alone
    built is there, and whether a read of old sessions had begun in it."""

    is_sign: bool
    had_begun: bool


def is_on(config) -> bool:
    """Whether old sessions are read, by `config`: true where it doesn't hold the key."""
    try:
        return bool(config[KEY])
    except KeyError:
        return True


def watch(env: Mapping[str, str] | None = None) -> Callable[[], bool]:
    """A look at the switch as it stands at each call, for a child that reads for long.
    While the config can't be read it gives the last value it had. Raises
    `moxi.config.ConfigError` when the config can't be read now."""
    from moxi import config

    reader = config.Config(settings.MODULE, settings.schema(), env=env)
    reader.start()
    return lambda: is_on(reader.current())


def settle(env: Mapping[str, str] | None = None, *, from_setup: bool = False,
           on_turned_off: Callable[[], object] | None = None) -> float | None:
    """The moment (seconds since the epoch), settled now if it wasn't (the module's
    text). None only for a caller other than setup (`from_setup` false) on a machine where
    memory was never set up. Calls `on_turned_off` right after it turned the switch off.
    Raises, with no moment written, `moxi.config.ConfigError` or `OSError` when the
    config can't be read or the switch can't be written, and `index.IndexUnreadable` or
    `sqlite3.Error` when the index or the state store can't be read now."""
    from moxi import config, modules, store

    sc = state.connect(env)
    try:
        with store.transaction(sc):
            first = state.read_first_setup(sc)
            if first.moment is not None:
                return first.moment
            seen = _seen_in_index(env)
            is_sign = (first.earlier or seen.is_sign
                       or modules.setup_ran(settings.MODULE))
            if not is_sign and not from_setup:
                return None
            if (is_sign and settings.read(env).source(KEY) == config.DEFAULT
                    and not (seen.had_begun or _asked(sc))):
                config.set_value(settings.MODULE, KEY, value=False, by=BY)
                if on_turned_off is not None:
                    on_turned_off()
            moment = time.time()
            state.write_moment(sc, moment)
            return moment
    finally:
        sc.close()


def settle_errors() -> tuple[type[Exception], ...]:
    """What `settle` raises when it can't settle the moment now."""
    import sqlite3

    from moxi.config import ConfigError
    from moxi.store import StoreError

    return (ConfigError, OSError, StoreError, sqlite3.Error, state.Late,
            index.IndexUnreadable)


def read_moment(env: Mapping[str, str] | None = None) -> float | None:
    """The moment as it stands: None where it isn't settled, or there is no state store.
    Opens the store read-only and leaves earlier schemas as they are."""
    def read(conn):
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' "
                        "AND name = 'first_setup'").fetchone() is not None:
            return state.read_first_setup(conn).moment
        return None

    return state.read_quietly(read, env, timeout_s=0.05)


def has_begun(env: Mapping[str, str] | None = None) -> bool:
    """Whether a read of old sessions had begun here (the module's text). Raises as
    `settle` does when the index or the state store can't be read now."""
    sc = state.connect(env)
    try:
        return _seen_in_index(env).had_begun or _asked(sc)
    finally:
        sc.close()


class Taken(NamedTuple):
    """What taking old sessions out takes from the index in use, each session as `(harness,
    session id)`."""

    #: Those that hold something from before the moment.
    old: frozenset[tuple[str, str]]
    #: The newer Codex ones that hold a line no file can give again and nothing tells from an
    #: old one.
    untold: frozenset[tuple[str, str]]
    #: Those of the session table whose newest time is old and of which the index holds no
    #: line: only their name and folder.
    entries: frozenset[tuple[str, str]]
    #: With a removal planned, sessions indexed under a harness config leaves out.
    excluded: frozenset[tuple[str, str]] = frozenset()
    #: With a removal planned, sessions from either group with no readable file.
    lost: frozenset[tuple[str, str]] = frozenset()


def count_kept(moment: float, env: Mapping[str, str] | None = None, *, conn=None) -> int:
    """How many sessions the index in use holds something of from before `moment`: 0 with no
    index. Uses the open generation when given. Raises `index.IndexUnreadable` when
    it can't be read now."""
    if conn is not None:
        with name_damage(env):
            old, untold = _old_in(conn, moment)
            lost = without_file(untold, conn, env)
        return len(old) + sum(harness != "codex" for harness, _session in lost)
    try:
        with index.open_read(env) as reader:
            return count_kept(moment, env, conn=reader.conn)
    except index.IndexMissing:
        return 0


def to_take_out(moment: float, env: Mapping[str, str] | None = None, *,
                for_removal: bool = False) -> Taken:
    """What taking old sessions out would take now, by the rule for a stored row
    (`is_surely_new`). A session whose rows only lack what tells their age counts where no
    file gives it again, since a file does tell. With no index only the session table counts.
    With `for_removal`, include excluded harnesses and look for readable files for every
    session in the question. Raises `index.IndexUnreadable` when the index or session table
    can't be read now, or the index is damaged where this looks."""
    listed = _old_entries(moment, env)
    try:
        reader = index.open_read(env)
    except index.IndexMissing:
        return Taken(frozenset(), frozenset(), frozenset(listed))
    with reader, name_damage(env):
        old, untold = _old_in(reader.conn, moment)
        held = set(reader.conn.execute("SELECT harness, session_id FROM rows UNION "
                                       "SELECT harness, session_id FROM tails"))
        excluded = set()
        if for_removal and index.stored_redact_version(reader.conn) >= rows.redact_version():
            wanted = set(settings.read(env)["harnesses"])
            excluded = {key for key in held if key[0] not in wanted}
        lost = without_file(untold | old | excluded if for_removal else untold, reader.conn, env)
    untold_lost = untold & lost
    codex = {key for key in untold_lost if key[0] == "codex"}
    return Taken(frozenset(old | untold_lost - codex), frozenset(codex),
                 frozenset(listed - held), frozenset(excluded),
                 frozenset(lost) if for_removal else frozenset())


class PartialDamage(index.IndexUnreadable):
    """Damage encountered after an index opened, with the steps for replacing it."""

    def __init__(self, exc: Exception, env):
        self.problem = f"The index in use is damaged in part ({exc})"
        self.fix = ("To build it anew from your session files, which leaves out what has "
                    f"no file: delete the folder {index.index_dir(env)}, then {REINDEX_LINE}")
        super().__init__(f"{self.problem}, so what it holds can't be counted or taken out. "
                         f"{self.fix}")


@contextmanager
def name_damage(env) -> Iterator[None]:
    """Raise `index.IndexUnreadable` for an SQLite error in the block that says the index is
    damaged, in a file that still opens. A rebuild stops there too, so no command replaces
    it."""
    import sqlite3

    try:
        yield
    except sqlite3.DatabaseError as exc:
        if not _is_damage(exc):
            raise
        raise PartialDamage(exc, env) from exc


def _old_entries(moment: float, env) -> set[tuple[str, str]]:
    """Each session of the table whose newest time is before `moment`."""
    import sqlite3

    from moxi.store import StoreError

    if not state.path(env).exists():
        return set()
    try:
        sc = state.connect(env, create=False)
        try:
            return table.older(sc, moment)
        finally:
            sc.close()
    except (OSError, StoreError, sqlite3.Error, state.Late) as exc:
        raise index.IndexUnreadable(f"memory's session table can't be read now: {exc}"
                                    ) from None


def holds_old(conn, moment: float) -> bool:
    """Whether the index `conn` opens holds something from before `moment`."""
    old, _ = _old_in(conn, moment)
    return bool(old)


def snapshot_holds_old(snapshot_dir: Path, moment: float) -> bool:
    """Whether the memory snapshot in `snapshot_dir` holds something from before `moment`;
    true for one that can't be read, which may."""
    import sqlite3

    from moxi import store

    from .snapshot_index import copy_path

    try:
        conn = store.connect_read_only(copy_path(snapshot_dir))
        try:
            return holds_old(conn, moment)
        finally:
            conn.close()
    except (store.StoreError, sqlite3.Error):
        return True


def export_holds_old(sessions_dir: str | os.PathLike, moment: float) -> bool:
    """Whether a session file of an export (`sessions_dir` holds them) holds a line from
    before `moment`, or can't be read. False where there is none."""
    for path in sorted(Path(sessions_dir).glob("*.jsonl")):
        try:
            with path.open(encoding="utf-8") as fh:
                if any(isinstance(at := json.loads(line).get("time"), int | float)
                       and at < moment for line in fh if line.strip()):
                    return True
        except (OSError, ValueError, AttributeError):
            return True
    return False


def _old_in(conn, moment: float) -> tuple[set[tuple[str, str]], set[tuple[str, str]]]:
    """The sessions with a row or a tail surely from before `moment`, and those of the rest
    with one whose age its row doesn't tell. An OpenCode call goes by an older message of
    its session, which counts here itself."""
    held = ("(SELECT harness, session_id FROM rows UNION "
            "SELECT harness, session_id FROM tails) AS held")
    of_it = "harness = held.harness AND session_id = held.session_id"
    old = set(conn.execute(
        f"SELECT harness, session_id FROM {held} WHERE "
        f"EXISTS (SELECT 1 FROM rows WHERE {of_it} AND +time < ?) OR "
        f"EXISTS (SELECT 1 FROM tails WHERE {of_it} AND +time < ?)", (moment, moment)))
    untold = set(conn.execute("SELECT harness, session_id FROM rows WHERE time IS NULL UNION "
                              "SELECT harness, session_id FROM tails WHERE time IS NULL"))
    codex = set(conn.execute(f"SELECT harness, session_id FROM {held} "
                             "WHERE harness = 'codex'"))
    for key in codex - old:
        begun = [turn_time(turn_id) for (turn_id,) in conn.execute(
            "SELECT turn_id FROM rows WHERE harness = ? AND session_id = ? UNION "
            "SELECT turn_id FROM tails WHERE harness = ? AND session_id = ?", (*key, *key))]
        if any(at is not None and at < moment for at in begun):
            old.add(key)
        elif None in begun:
            untold.add(key)
    return old, untold - old


def without_file(sessions: Iterable[tuple[str, str]], conn,
                 env: Mapping[str, str] | None = None) -> set[tuple[str, str]]:
    """Those of `sessions` the index `conn` opens has rows of and no file memory can read
    now gives again: each file is gone, compressed, or can't be read by a rebuild now
    (`ingest.readable_now`). Raises `index.IndexUnreadable` when the index is damaged where
    this looks."""
    from moxi_sessions import api

    from .ingest import COMPRESSED, readable_now, source_key

    compressed = json.dumps(COMPRESSED)
    is_readable = readable_now()

    def has_file(harness: str, session_id: str) -> bool:
        own = conn.execute("SELECT source, reuse FROM sources WHERE harness = ? "
                           "AND session_id = ?", (harness, session_id)).fetchall()
        if any(reuse != compressed and is_readable(harness, source) for source, reuse in own):
            return True
        found = api.find(harness, session_id, include_archives=True)
        return any(not hit.compressed and (harness == "opencode" or is_readable(
            harness, source_key(hit.source))) for hit in found.hits)

    with name_damage(env):
        return {key for key in sessions if not has_file(*key)}


def turn_time(turn_id: str | None) -> float | None:
    """When a Codex turn began, by its id: Codex makes it a UUID of version 7, which opens
    with the time in milliseconds. None for an id of another form. A line copied into a fork
    is written with the time of the copy and keeps the id of its turn."""
    import uuid

    try:
        parsed = uuid.UUID(turn_id or "")
    except ValueError:
        return None
    return (parsed.int >> 80) / 1000 if parsed.version == 7 else None


def is_surely_new(stored: Iterable[Mapping[str, Any]],
                  moment: float) -> Callable[[Mapping[str, Any]], bool]:
    """What tells, by the stored rows and tails of one session alone (`stored`, each its
    columns by name), whether one of them was surely written at `moment` or later:

    - its time is, and it has one;
    - for Codex, so is its turn's (`turn_time`);
    - for an OpenCode tool call or result, no message of its session, or of its subagent, is
      older or has no time, since a fork gives a copied call the time of the copy."""
    def agent(row: Mapping[str, Any]) -> str | None:
        return row.get("agent_id")

    def is_call(row: Mapping[str, Any]) -> bool:
        return row.get("kind", rows.TOOL) == rows.TOOL      # a tail has no kind

    def is_since(at: float | None) -> bool:
        return at is not None and at >= moment

    begun_before = {agent(row) for row in stored
                    if not is_call(row) and not is_since(row["time"])}

    def is_new(row: Mapping[str, Any]) -> bool:
        if not is_since(row["time"]):
            return False
        if row["harness"] == "codex":
            return is_since(turn_time(row["turn_id"]))
        return not (row["harness"] == "opencode" and is_call(row)
                    and agent(row) in begun_before)

    return is_new


def forget_removal(env: Mapping[str, str] | None = None, *,
                   is_on: Callable[[], bool] | None = None) -> bool:
    """Forget that old sessions are to be taken out (`state.ask_removal`); with `is_on`,
    only if it says that they are on. It is asked while nobody else can write the store, so
    a request made right after they were turned off is never the one forgotten. Returns
    whether there was one to forget. Makes no store where there is none."""
    from moxi import store

    try:
        sc = state.connect(env, create=False)
    except store.StoreError:
        return False
    try:
        if state.read_removal(sc) is None:
            return False
        with store.transaction(sc):
            if is_on is not None and not is_on():
                return False
            state.clear_removal(sc)
            return True
    finally:
        sc.close()


def mark(conn, moment: float) -> None:
    """Write on the generation `conn` opens that lines from before `moment` are left out
    of it."""
    if index.meta_get(conn, LEFT_OUT_KEY) is None:
        index.meta_set(conn, LEFT_OUT_KEY, moment)


def is_marked(conn) -> bool:
    """Whether a child left old lines out of the generation `conn` opens."""
    return index.meta_get(conn, LEFT_OUT_KEY) is not None


def take_in_again(conn) -> None:
    """Make the next walks read every source of a marked generation from its start: clear
    each source's cursor and reuse value (a compressed rollout, which is never read, keeps
    its), each folder's last walk, the counts of what was listed, the pause after an
    unfinished walk, and `first_read`, then the mark, in one transaction. Does nothing
    to a generation with no mark."""
    from moxi import store

    from . import roots
    from .ingest import COMPRESSED

    if not is_marked(conn):
        return
    with store.transaction(conn):
        conn.execute("UPDATE sources SET cursor = NULL, reuse = NULL "
                     "WHERE reuse IS NOT ?", (json.dumps(COMPRESSED),))
        for harness, records in roots.read_all(conn).items():
            roots.write(conn, harness, roots.never_listed(records))
        conn.execute("DELETE FROM meta WHERE key GLOB 'last_walk.*' "
                     "OR key GLOB 'listed.*' OR key IN (?, ?)",
                     (LEFT_OUT_KEY, FIRST_READ_PAUSE_KEY))
        index.meta_set(conn, "first_read", 0)


def _seen_in_index(env) -> _Index:
    import sqlite3

    from .importer import IMPORTED_KEY

    try:
        reader = index.open_read(env)
    except index.IndexMissing:
        return _Index(is_sign=False, had_begun=False)
    except index.IndexUnreadable:
        if not _holds_no_index(env):
            raise
        return _Index(is_sign=True, had_begun=False)
    try:
        with reader:
            was_listed = reader.conn.execute(
                "SELECT 1 FROM meta WHERE key GLOB 'listed.*' LIMIT 1").fetchone() is not None
            if index.meta_get(reader.conn, IMPORTED_KEY) is not None:
                return _Index(is_sign=was_listed, had_begun=was_listed)
            if is_marked(reader.conn):
                return _Index(is_sign=True, had_begun=False)
            return _Index(is_sign=True, had_begun=was_listed or index.meta_get(
                reader.conn, "first_read") == "1")
    except sqlite3.DatabaseError as exc:
        if not _is_damage(exc):
            raise
        return _Index(is_sign=True, had_begun=False)


def why_it_stays(exc: Exception, env: Mapping[str, str] | None = None) -> IndexStays | None:
    """Why a rebuild with old sessions off leaves the index in use, which
    `index.open_read` just refused with `exc`; None when nothing it holds can be kept: it is
    gone, damaged or holds no index."""
    fault = _fault(env)
    if fault in (_Fault.GONE, _Fault.DAMAGED):
        return None
    return IndexStays(str(exc), is_newer=fault is _Fault.NEWER,
                      can_rebuild=not isinstance(exc, index.PointerUnreadable))


def is_busy(exc: Exception) -> bool:
    """Whether an SQLite error says that another connection holds the database."""
    import sqlite3

    return getattr(exc, "sqlite_errorcode", 0) & 0xFF in (sqlite3.SQLITE_BUSY,
                                                          sqlite3.SQLITE_LOCKED)


def _holds_no_index(env) -> bool:
    """Whether the generation in use, which `index.open_read` couldn't read, is a damaged
    file or holds no index. False for one that is only locked or busy, that a newer memory
    wrote, or that can't be opened to tell."""
    return _fault(env) is _Fault.DAMAGED


def _fault(env) -> _Fault:
    import sqlite3

    from moxi import store

    try:
        n = index.current(env)
    except index.IndexUnreadable:
        return _Fault.NOW
    if n is None:
        return _Fault.GONE
    try:
        conn = store.connect_read_only(index.db_path(n, env))
    except store.StoreError:
        return _Fault.GONE
    except sqlite3.DatabaseError as exc:
        return _Fault.DAMAGED if _is_damage(exc) else _Fault.NOW
    try:
        version = index.schema_version(conn)
        if version > len(index.SCHEMA):
            return _Fault.NEWER
        has_meta = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' "
                                "AND name = 'meta'").fetchone() is not None
        return _Fault.NOW if version >= 1 and has_meta else _Fault.DAMAGED
    except sqlite3.DatabaseError as exc:
        return _Fault.DAMAGED if _is_damage(exc) else _Fault.NOW
    finally:
        conn.close()


def _is_damage(exc) -> bool:
    """Whether an SQLite error says that the file is damaged or is no database."""
    import sqlite3

    return getattr(exc, "sqlite_errorcode", 0) & 0xFF in (sqlite3.SQLITE_CORRUPT,
                                                          sqlite3.SQLITE_NOTADB)


def _asked(sc) -> bool:
    """Whether a request or a rebuild is waiting, running or was cut off."""
    return (state.read_request(sc) is not None or state.read_entry(sc) is not None
            or state.read_unfinished(sc) is not None)


__all__ = ["BY", "DISABLE_LINE", "ENABLE_LINE", "KEY", "LEFT_OUT_KEY", "REINDEX_LINE",
           "REMOVE_LINE", "UPDATE_LINE", "IndexStays", "Taken", "count_kept",
           "forget_removal", "has_begun", "holds_old", "is_busy", "is_marked", "is_on",
           "is_surely_new", "mark", "read_moment", "settle", "settle_errors",
           "take_in_again", "to_take_out", "turn_time", "watch", "why_it_stays",
           "without_file"]
