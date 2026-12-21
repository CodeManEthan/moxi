"""A module's SQLite stores: one way to open them, change them and move their schema forward.

- `connect` opens a store with the same settings everywhere: write-ahead logging on a
  store it creates, `synchronous=NORMAL`, a busy timeout, foreign keys on, and no implicit
  transactions. A store it creates is private to its owner from its first byte, and so
  is each directory it creates on the way; a directory that is already there is left as
  it is.
- `transaction` runs a block in one `BEGIN IMMEDIATE` transaction.
- `migrate` walks the store's `user_version` forward through a list of steps, each step
  and its version bump in one transaction, so two processes never run a step twice.
- `may_change` holds the same gate and transaction for a schema repair outside the
  numbered steps.
- `update` opens a store, runs one change in one transaction and closes it.

The caller owns a connection's lifetime: a daemon keeps one, a command opens and closes
one. `sqlite3` is imported only inside the functions, so importing this module is cheap.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

TYPE_CHECKING = False
if TYPE_CHECKING:
    import sqlite3
    from typing import TypeVar

    T = TypeVar("T")

_BINARY = getattr(os, "O_BINARY", 0)
_WINDOWS = sys.platform == "win32"


class StoreError(Exception):
    """A store can't be opened or changed as asked."""


class StoreTooNew(StoreError):
    """The store was written by a newer version of its module than the one running.

    Its schema version is past every step this version knows, so this version must not
    write to it. A command that stops on this exits `exit_code` (refused).
    """

    exit_code = 3

    def __init__(self, path: str, version: int, known: int):
        self.version = version
        self.known = known
        where = path or "the store"
        super().__init__(f"{where} is at schema version {version}, newer than the {known} "
                         "this version knows; upgrade the module that owns it")


class StoreUpgradeRefused(StoreTooNew):
    """Loose code was not allowed to move another Moxi copy's store forward."""

    def __init__(self, path: str, version: int, known: int, source, owner):
        self.path = path
        self.version = version
        self.known = known
        self.source = source.kind
        self.checkout = source.root if source.kind == "checkout" else None
        self.owner = owner.kind if owner is not None else None
        self.owner_root = owner.root if owner is not None else None
        where = path or "the store"
        runner = (f"the checkout at {source.root}" if source.kind == "checkout"
                  else "this loose copy of Moxi")
        if owner is None:
            whose = "has no store owner claim"
        elif owner.kind == "installed":
            whose = f"belongs to the installed Moxi environment at {owner.root}"
        else:
            whose = f"belongs to the checkout at {owner.root}"
        from . import CHECKOUT_STORE_UPGRADE_ENV

        StoreError.__init__(
            self,
            f"{where} is at schema version {version}; {runner} knows version {known}, but "
            f"the store {whose}. Nothing was changed. Use or upgrade the Moxi that owns "
            f"the store, or set {CHECKOUT_STORE_UPGRADE_ENV}=1 for this command to let "
            "this code upgrade it."
        )


def connect(path: str | os.PathLike, *, private: bool = True, create: bool = True,
            timeout_s: float = 5.0, check_same_thread: bool = True) -> sqlite3.Connection:
    """Open the SQLite store at `path` and return its connection.

    A missing file raises `StoreError` with `create=False`. With `create=True` each
    missing directory on the way to it is made, one level at a time, the file is created
    0600 before SQLite opens it (on Windows with an access list that grants only the
    current user), and the store is switched to write-ahead logging. While another
    connection holds the new store's write lock (another process opening it at the same
    time) the switch is tried again for up to `timeout_s` seconds.

    `private` covers only what this call creates: with `private=True` each directory it
    makes is 0700 (on Windows given the owner-only access list), and with `private=False`
    it gets the default mode. A directory that already exists is never changed, its mode,
    owner and access list kept, and a symbolic link on the way is followed as any open
    follows it. So a store placed in a shared or linked directory the user chose opens
    there, private as a file, and the directory stays as the user set it.

    SQLite makes the store's `-wal` and `-shm` files itself. On POSIX they take the store
    file's mode, so they are 0600 too. On Windows they take the access list their
    directory passes down: in a directory this call creates that list is owner-only, so
    they are owner-only as well, but in an existing directory whose list lets others read,
    those others can read them, and the `-wal` holds the latest writes until a checkpoint
    moves them into the owner-only store file. Nothing here changes that: a store placed
    in a shared Windows directory takes that directory's list for these two files.

    An existing store is opened as it is: nothing is written to it. Its journal mode is
    read, and one warning is logged when it is not `wal`. With `create=True`, an empty
    file (another process created it a moment ago and has not yet opened it) counts as
    one this call creates; with `create=False` it is opened as it is, like any other, so
    a call that may not create writes nothing.

    Every connection then gets `synchronous=NORMAL`, a busy timeout of `timeout_s` seconds
    and foreign keys on, and runs with no implicit transactions (`isolation_level=None`):
    each statement commits by itself unless a `transaction` holds it.
    `check_same_thread` is passed to `sqlite3.connect` as given.

    `path` names a file: `":memory:"`, SQLite's name for a database held in memory, raises
    `StoreError`, since a store is a file.
    """
    import sqlite3

    path = Path(path)
    if str(path) == ":memory:":
        raise StoreError("':memory:' is SQLite's in-memory database, not a store file; "
                         "give the path of the store's file")
    fresh = False
    if not path.exists():
        if not create:
            raise StoreError(f"{path} does not exist")
        from .files import _make_dirs

        _make_dirs(path.parent, private=private)
        try:
            _create_file(path)
            fresh = True
        except FileExistsError:
            pass  # another process created it first; it is opened below like any other
    if not fresh and create:
        try:
            fresh = path.stat().st_size == 0
        except FileNotFoundError:
            raise StoreError(f"{path} was removed while it was being opened") from None
    conn = sqlite3.connect(path, timeout=timeout_s, isolation_level=None,
                           check_same_thread=check_same_thread)
    try:
        conn.execute(f"PRAGMA busy_timeout = {int(timeout_s * 1000)}")
        if fresh:
            _switch_to_wal(conn, timeout_s)
        else:
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            if str(mode).lower() != "wal":
                import logging

                logging.getLogger("moxi.store").warning(
                    "%s uses journal mode %s, not wal; it is opened as it is", path, mode)
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA foreign_keys = ON")
    except BaseException:
        conn.close()
        raise
    return conn


def connect_read_only(path: str | os.PathLike, *, timeout_s: float = 5.0,
                      check_same_thread: bool = True) -> sqlite3.Connection:
    """Open an existing SQLite store with filesystem and SQL writes disabled.

    The URI's ``mode=ro`` prevents SQLite from creating the database or its sidecars;
    ``query_only`` also refuses write statements. The caller closes the connection.
    """
    import sqlite3

    path = Path(path)
    if not path.exists():
        raise StoreError(f"{path} does not exist")
    uri = path.resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=timeout_s, isolation_level=None,
                           check_same_thread=check_same_thread)
    try:
        conn.execute(f"PRAGMA busy_timeout = {int(timeout_s * 1000)}")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA query_only = ON")
    except BaseException:
        conn.close()
        raise
    return conn


def _switch_to_wal(conn: sqlite3.Connection, timeout_s: float) -> None:
    """Switch the fresh store on `conn` to write-ahead logging, waiting up to `timeout_s`
    seconds while another connection writes it.

    The switch reads the store's header and then asks for the write lock. SQLite answers
    a reader that asks for the write lock while another connection holds it with
    "database is locked" at once, without the busy timeout, since waiting could deadlock.
    Another process opening the same new store at once (switching it too, or writing its
    schema) holds that lock for a moment, so the switch is tried again, its read lock let
    go in between, until the timeout runs out; then the last error is raised.
    """
    import sqlite3
    import time

    deadline = time.monotonic() + timeout_s
    pause_s = 0.001
    while True:
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            return
        except sqlite3.OperationalError as exc:
            busy = getattr(exc, "sqlite_errorcode", 0) & 0xFF == sqlite3.SQLITE_BUSY
            left_s = deadline - time.monotonic()
            if not busy or left_s <= 0:
                raise
        time.sleep(min(pause_s, left_s))
        pause_s = min(pause_s * 2, 0.05)


def _create_file(path: Path) -> None:
    """Create the empty file `path`, readable and writable only by its owner. Raises
    `FileExistsError` when something is there already."""
    if _WINDOWS:
        from . import _win

        _win.private_file(path)
        return
    os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _BINARY, 0o600))


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Run the block in one transaction that holds the store's write lock from its start.

    `BEGIN IMMEDIATE` on entry; `COMMIT` when the block ends, or `ROLLBACK` and the
    exception raised again when it raises. A `COMMIT` that fails (the store busy past the
    timeout) is rolled back too and its error raised, so the connection is left out of a
    transaction and the block's changes are not kept. The connection must be one `connect`
    opened (no implicit transactions) and must not be in a transaction already.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    if not conn.in_transaction:
        raise StoreError("the transaction was ended inside its block")
    try:
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def migrate(conn: sqlite3.Connection,
            steps: Sequence[str | Callable[[sqlite3.Connection], None]]) -> int:
    """Bring the store's schema up to `len(steps)` and return the version it ends at.

    The store's `PRAGMA user_version` counts the steps already run. Each step past it runs
    in its own `BEGIN IMMEDIATE` transaction, with the version read again under that lock
    and bumped before the commit, so two processes migrating one store run each step once.
    A step is SQL text (one or more statements, run one at a time inside the transaction)
    or a callable given the connection; a callable must not commit or roll back. A step
    that raises rolls back its own changes and leaves the store at the version before it.

    A store whose version is past `len(steps)` was written by a newer version of its
    module: `StoreTooNew`. Loose code that does not own a store with a pending step
    raises `StoreUpgradeRefused` before the step runs, and leaves a note of it that
    `moxi doctor` shows. A store at version 0 is never
    refused. Code that owns no store may also finish one that such code began, until an
    installed copy or a checkout claims it or other code opens it at its own version.
    """
    from . import _store_claim

    known = len(steps)
    while True:
        version = _version(conn)
        if version > known:
            raise StoreTooNew(_db_path(conn), version, known)
        if version == known:
            _store_claim.claim_current(conn, known)
            return known
        found = _store_claim.source()  # every filesystem look is before the write lock
        test_owned = _store_claim.test_owned(conn, found, version)
        conn.execute("BEGIN IMMEDIATE")
        try:
            version = _version(conn)
            if version > known:
                raise StoreTooNew(_db_path(conn), version, known)
            if version == known:
                _store_claim.in_use(conn, found)
                conn.execute("COMMIT")
                return known
            _gate(conn, found, version, known, test_owned=test_owned)
            step = steps[version]
            if callable(step):
                step(conn)
            else:
                for statement in _statements(step):
                    conn.execute(statement)
            if not conn.in_transaction:
                raise StoreError(f"migration step {version + 1} ended its own transaction")
            conn.execute(f"PRAGMA user_version = {version + 1}")
            _store_claim.after_step(conn, found, version + 1)
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise


@contextmanager
def may_change(conn: sqlite3.Connection, *, known: int) -> Iterator[sqlite3.Connection]:
    """Hold one transaction in which a non-numbered schema repair may run.

    The loaded Moxi packages are judged before the write lock. Under the lock the store's
    version and claim are read again, and the same rule as a pending migration step is
    applied. A store past ``known`` raises `StoreTooNew`; refused loose code raises
    `StoreUpgradeRefused` and leaves the same note for `moxi doctor` as `migrate`. The
    caller must check that a repair is needed before entering, check again inside, and
    make every repair write inside the block.
    """
    from . import _store_claim

    version = _version(conn)
    if version > known:
        raise StoreTooNew(_db_path(conn), version, known)
    found = _store_claim.source()
    test_owned = _store_claim.test_owned(conn, found, version)
    conn.execute("BEGIN IMMEDIATE")
    try:
        version = _version(conn)
        if version > known:
            raise StoreTooNew(_db_path(conn), version, known)
        _gate(conn, found, version, known, test_owned=test_owned)
        yield conn
        if not conn.in_transaction:
            raise StoreError("the schema repair ended its own transaction")
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def _gate(conn: sqlite3.Connection, found, version: int, known: int, *,
          test_owned: bool | None) -> None:
    """Ask the gate under the write lock. A refusal ends the transaction first, then
    leaves its note for `moxi doctor`, which never waits or fails."""
    from . import _store_claim

    try:
        _store_claim.before_step(conn, found, version, known,
                                 StoreUpgradeRefused, test_owned=test_owned)
    except StoreUpgradeRefused as refused:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        _store_claim.note_refusal(refused)
        raise


def _version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def _db_path(conn: sqlite3.Connection) -> str:
    for _seq, name, file in conn.execute("PRAGMA database_list"):
        if name == "main":
            return file or ""
    return ""


def _statements(script: str) -> Iterator[str]:
    """The statements of `script`, one at a time.

    `executescript` would commit the transaction first, so a step's text is split here
    with SQLite's own test for a complete statement, which knows about quoted text and
    trigger bodies. Text that holds no statement (blank, or only comments) is skipped.
    """
    import sqlite3

    pieces = script.split(";")
    buffer = ""
    for index, piece in enumerate(pieces):
        buffer += piece
        if index < len(pieces) - 1:
            buffer += ";"
        if sqlite3.complete_statement(buffer):
            if _has_sql(buffer):
                yield buffer
            buffer = ""
    if _has_sql(buffer):
        yield buffer + ";"


def _has_sql(text: str) -> bool:
    """Whether `text` holds anything but blanks, semicolons and comments."""
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in " \t\r\n\f;":
            i += 1
        elif text.startswith("--", i):
            end = text.find("\n", i)
            i = n if end < 0 else end + 1
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
        else:
            return True
    return False


def update(path: str | os.PathLike, fn: Callable[[sqlite3.Connection], T],
           **connect_args) -> T:
    """Open the store at `path`, run `fn(conn)` in one transaction, close it, and return
    what `fn` returned. `connect_args` go to `connect`. If `fn` raises, nothing it did is
    kept."""
    conn = connect(path, **connect_args)
    try:
        with transaction(conn):
            return fn(conn)
    finally:
        conn.close()


__all__ = ["StoreError", "StoreTooNew", "StoreUpgradeRefused", "connect",
           "connect_read_only", "transaction", "migrate", "may_change", "update"]
