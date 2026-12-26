"""Old sessions: the switch that keeps them out of memory, and the moment that says
which they are.

**The switch** is config `ingest.old_sessions` (`KEY`), on by default and read at each use.

**The moment** is when memory was set up on this machine. It is kept in the state store
(`state.first_setup`), written once and never moved, so a rebuild, a deleted index and an
update keep it. On a machine where memory was in use before it kept the moment, it is the
time of the first setup or ingest child since.

**`settle()`** is the one place that writes the moment. Setup calls it, and so does every
ingest child before it records or reads anything. In one write transaction on the state
store it returns the moment if there is one, and otherwise:

- With no sign of an earlier memory, setup writes the moment. A child writes nothing and
  gets None: setup hasn't run yet, so it reads nothing.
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
counts. A damaged index file, or one that holds no index, shows no read.

An index that can't be read just now (its lock stayed held, SQLite is busy) or that a newer
memory wrote says nothing of a read, so nothing is settled from it. Nor is anything when the
switch can't be written, which comes before the moment. `settle()` raises then, and the next
call tries again.

**With the switch off** the ingest child reads as ever but for this: a line written before
the moment gives no row (`rows.Policy.not_before`; the text of `moxi_memory.rows` says how
a copied line and one with no time are judged), and folders are listed from the moment on.
What the index already holds stays, through a rebuild too. Turned off while a child reads old
sessions (`watch`), it stops that child within a batch.

**The index's mark.** `meta` key `LEFT_OUT_KEY` holds the moment of a generation from which
a child left old lines out; a child with the switch off writes it before it reads anything
(`mark`). Under it a folder listed from the moment on counts as listed whole. A child that
finds the mark and the switch on clears, in one transaction, what says that a source or a
folder was read (`take_in_again`), so the walks after it read everything from the start.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from typing import NamedTuple

from . import index, settings, state

#: The config key of the switch.
KEY = "ingest.old_sessions"
#: The `meta` key of a generation from which a child left old lines out: the moment.
LEFT_OUT_KEY = "left_out_before"
#: Who the config's history names when `settle` turns the switch off.
BY = "moxi memory setup"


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


def settle(env: Mapping[str, str] | None = None, *, from_setup: bool = False) -> float | None:
    """The moment (seconds since the epoch), settled now if it wasn't (the module's
    text). None only for a child (`from_setup` false) on a machine where memory was never
    set up. Raises, with no moment written, `moxi.config.ConfigError` or `OSError` when the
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
            moment = time.time()
            state.write_moment(sc, moment)
            return moment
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
    its), each folder's last walk, the counts of what was listed and `first_read`, then
    the mark, in one transaction. Does nothing to a generation with no mark."""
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
                     "OR key GLOB 'listed.*' OR key = ?", (LEFT_OUT_KEY,))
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
            return _Index(is_sign=True, had_begun=was_listed or index.meta_get(
                reader.conn, "first_read") == "1")
    except sqlite3.DatabaseError as exc:
        if not _is_damage(exc):
            raise
        return _Index(is_sign=True, had_begun=False)


def _holds_no_index(env) -> bool:
    """Whether the generation in use, which `index.open_read` couldn't read, is a damaged
    file or holds no index. False for one that is only locked or busy, that a newer memory
    wrote, or that can't be opened to tell."""
    import sqlite3

    from moxi import store

    n = index.current(env)
    if n is None:
        return False
    try:
        conn = store.connect_read_only(index.db_path(n, env))
    except store.StoreError:
        return False
    except sqlite3.DatabaseError as exc:
        return _is_damage(exc)
    try:
        return index.schema_version(conn) < 1 or conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'meta'"
        ).fetchone() is None
    except sqlite3.DatabaseError as exc:
        return _is_damage(exc)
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


__all__ = ["BY", "KEY", "LEFT_OUT_KEY", "is_marked", "is_on", "mark", "settle",
           "take_in_again", "watch"]
