"""Judge which Moxi code may move a SQLite store's numbered schema forward.

An installed process is one whose loaded Moxi package files all lie in this
interpreter's site folders. Any other package makes it loose. Loose packages under one
checkout make the process that checkout; a plain copy, a zip, a package with no file or
packages from two checkouts own no store.

Each loaded Moxi package is judged once. The first migration that has a pending step (or
an installed core that may have to claim a current store) covers every Moxi package
loaded then. A package imported later is judged when a store is next opened with a
pending step or possible installed claim. The filesystem look is always before the
store's write lock.

The claim is one row in ``_moxi_store_owner``, outside every module's numbered schema.
Older Moxi copies ignore it. A missing or unreadable claim never grants an upgrade, and
one that can't be written never stops an installed copy.

A new store is never gated, and it stays new until it reaches the version its maker knew.
A maker that owns no store leaves the ``new`` mark with that version in the same row, so
another process, or the next run after one that stopped halfway, carries the store on.
The mark goes with the step that reaches the version, or when other code opens the store
at that code's own version, which puts it in use; from then on the gate holds. A Moxi
older than this rule can't take the mark off.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass

from . import _checkout_store_upgrade

OWNER_TABLE = "_moxi_store_owner"
_INSTALLED = "installed"
_CHECKOUT = "checkout"
_LOOSE = "loose"
_NEW = "new"


@dataclass(frozen=True)
class Source:
    """The loaded process's kind and, for an owner, its resolved root."""

    kind: str
    root: str | None = None


@dataclass(frozen=True)
class Owner:
    """One store's recorded kind and resolved root."""

    kind: str
    root: str


_packages: dict[str, Source] = {}
_sites: tuple[str, ...] | None = None


def reset() -> None:
    """Forget the process-location cache. A focused test uses this seam."""
    global _sites
    _packages.clear()
    _sites = None


def source() -> Source:
    """Judge every loaded Moxi package not judged earlier, and combine the answers.

    One loose package makes the process loose. It is a checkout only when every loose
    package belongs to the same checkout; installed packages do not change that owner.
    """
    from . import code

    grouped = code._module_files(moxi_only=True, grouped=True, include_missing=True)
    for package, files in grouped.items():
        if package not in _packages:
            _packages[package] = _package_source(files)
    if not _packages:
        return Source(_LOOSE)
    loose = [found for found in _packages.values() if found.kind != _INSTALLED]
    if not loose:
        return Source(_INSTALLED, _resolved(sys.prefix))
    roots = {found.root for found in loose}
    if len(roots) == 1 and None not in roots:
        return Source(_CHECKOUT, roots.pop())
    return Source(_LOOSE)


def core_may_be_installed() -> bool:
    """Whether the core's package file is in a site folder.

    A current store needs no full loaded-package look when even the core is loose: such a
    process has no installed claim to write.
    """
    module = sys.modules.get("moxi")
    path = getattr(module, "__file__", None)
    return isinstance(path, str) and _file_is_installed(path)


def owner(conn) -> Owner | None:
    """Read the store's claim, or None when there is none or it can't be read."""
    row = _row(conn)
    return None if row is None or row[0] not in (_INSTALLED, _CHECKOUT) else Owner(*row)


def _row(conn) -> tuple[str, str] | None:
    """The reserved table's row. A table of another shape, such as a later core's, reads
    as no row."""
    import sqlite3

    try:
        row = conn.execute(f"SELECT kind, root FROM {OWNER_TABLE} LIMIT 1").fetchone()
    except sqlite3.DatabaseError:
        return None
    if row is None or not all(isinstance(value, str) for value in row):
        return None
    return row[0], row[1]


def _being_made(conn, version: int) -> bool:
    """Whether the store is new and hasn't reached the version its maker knew."""
    if version == 0:
        return True
    row = _row(conn)
    return (row is not None and row[0] == _NEW and row[1].isdecimal()
            and version < int(row[1]))


def claim_current(conn, known: int) -> None:
    """Best-effort claim of a store already at ``known``: an installed copy's own claim,
    and for any other code the end of a leftover ``new`` mark.

    It waits for no lock and never makes an otherwise successful open fail. The version
    and owner are read again under the lock; a changed store is left alone.
    """
    row = _row(conn)
    if row is not None and row[0] == _INSTALLED:
        return
    found = source() if core_may_be_installed() else Source(_LOOSE)
    if found.kind != _INSTALLED and (row is None or row[0] != _NEW):
        return
    old_timeout = int(conn.execute("PRAGMA busy_timeout").fetchone()[0])
    began = False
    try:
        conn.execute("PRAGMA busy_timeout = 0")
        conn.execute("BEGIN IMMEDIATE")
        began = True
        if _version(conn) == known:
            in_use(conn, found)
        conn.execute("COMMIT")
        began = False
    except Exception:
        if began and conn.in_transaction:
            conn.execute("ROLLBACK")
    finally:
        try:
            conn.execute(f"PRAGMA busy_timeout = {old_timeout}")
        except Exception:
            pass


def in_use(conn, found: Source) -> None:
    """Record, under the write lock, that code opened the store at its own version: an
    installed copy claims it, and any other code ends a ``new`` mark."""
    row = _row(conn)
    if found.kind == _INSTALLED:
        if row is None or row[0] != _INSTALLED:
            _set_owner(conn, found)
    elif row is not None and row[0] == _NEW:
        _set_owner(conn, None)


def test_owned(conn, found: Source, version: int) -> bool | None:
    """Whether a test owns the store, looked up before the write lock; None where the gate
    has no need to ask."""
    if (found.kind == _INSTALLED or _checkout_store_upgrade or _being_made(conn, version)
            or _own(owner(conn), found)):
        return None
    return _test_owns(_db_path(conn))


def before_step(conn, found: Source, version: int, known: int, refusal, *,
                test_owned: bool | None = None) -> None:
    """Gate one pending numbered step under its write lock and update its claim.

    ``refusal`` builds the public exception without this private module importing
    ``moxi.store`` back through a cycle. ``test_owned`` is the answer found before the
    lock; only a claim that changed in between leaves it to be asked here.
    """
    path = _db_path(conn)
    current = owner(conn)
    if _being_made(conn, version):
        if found.kind in (_INSTALLED, _CHECKOUT):
            _set_owner(conn, found)
        elif version == 0:
            _set_owner(conn, Source(_NEW, str(known)))
        return
    if found.kind == _INSTALLED:
        if current is None or current.kind != _INSTALLED:
            _set_owner(conn, found)
        return
    if _own(current, found):
        return
    if _checkout_store_upgrade:
        _set_owner(conn, found if found.kind == _CHECKOUT else None)
        return
    if _test_owns(path) if test_owned is None else test_owned:
        return
    raise refusal(path, version, known, found, current)


def after_step(conn, found: Source, version: int) -> None:
    """Take the ``new`` mark off, in the step's own transaction, once the store reached
    the version its maker knew."""
    if found.kind == _LOOSE and not _being_made(conn, version):
        row = _row(conn)
        if row is not None and row[0] == _NEW:
            _set_owner(conn, None)


def _own(current: Owner | None, found: Source) -> bool:
    """Whether the claim ``current`` is that of the very checkout ``found``."""
    return (found.kind == _CHECKOUT and current is not None
            and current.kind == _CHECKOUT and _same(current.root, found.root))


def _package_source(files: tuple[str | None, ...]) -> Source:
    loose_roots: set[str | None] = set()
    for path in files:
        if path is not None and _file_is_installed(path):
            continue
        # A folder that is gone names no checkout: the next ``.git`` above a removed
        # worktree may be another checkout's.
        if path is None or not os.path.isdir(os.path.dirname(path)):
            loose_roots.add(None)
            continue
        from ._guard_impl import checkout_of

        loose_roots.add(checkout_of(os.path.dirname(path)))
    if not loose_roots:
        return Source(_INSTALLED, _resolved(sys.prefix))
    if len(loose_roots) == 1 and None not in loose_roots:
        return Source(_CHECKOUT, loose_roots.pop())
    return Source(_LOOSE)


def _file_is_installed(path: str) -> bool:
    """Whether the loaded file lies in a site folder. Its own folder may be gone: an
    upgrade can remove it while the process that loaded it runs on."""
    if _in_archive(path):
        return False
    found = _resolved(os.path.dirname(path))
    return found is not None and any(_within(found, site_dir) for site_dir in _site_dirs())


def _in_archive(path: str) -> bool:
    """Whether the nearest thing above ``path`` that exists is a file, such as a zip."""
    above = os.path.dirname(path)
    while not os.path.lexists(above) and os.path.dirname(above) != above:
        above = os.path.dirname(above)
    return os.path.isfile(above)


def _site_dirs() -> tuple[str, ...]:
    global _sites
    if _sites is not None:
        return _sites
    import site
    import sysconfig

    candidates: list[str] = []
    paths = sysconfig.get_paths()
    candidates.extend(paths.get(name, "") for name in ("purelib", "platlib"))
    try:
        candidates.extend(site.getsitepackages())
    except AttributeError:
        pass
    users = site.getusersitepackages()
    candidates.extend(users if isinstance(users, list) else [users])
    prefixes = {_key(path) for path in (_resolved(sys.prefix), _resolved(sys.base_prefix))
                if path is not None}
    kept: dict[str, str] = {}
    for candidate in candidates:
        resolved = _resolved(candidate) if candidate else None
        if resolved is not None and _key(resolved) not in prefixes:
            kept.setdefault(_key(resolved), resolved)
    _sites = tuple(kept.values())
    return _sites


def _set_owner(conn, found: Source | None) -> None:
    """Replace the store's row inside the caller's transaction. A table this code can't
    write, such as a later core's, is left as it is: that reads as no claim."""
    import sqlite3

    conn.execute("SAVEPOINT _moxi_store_claim")
    try:
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS {OWNER_TABLE} ("
            "kind TEXT NOT NULL, root TEXT NOT NULL, "
            "CHECK (kind IN ('installed', 'checkout', 'new')))"
        )
        conn.execute(f"DELETE FROM {OWNER_TABLE}")
        if found is not None and found.root is not None:
            conn.execute(f"INSERT INTO {OWNER_TABLE} (kind, root) VALUES (?, ?)",
                         (found.kind, found.root))
    except (sqlite3.OperationalError, sqlite3.IntegrityError):
        if not conn.in_transaction:  # the error ended it: nothing is left to keep
            raise
        conn.execute("ROLLBACK TO _moxi_store_claim")
    conn.execute("RELEASE _moxi_store_claim")


def _test_owns(path: str) -> bool:
    """Whether the active test fence owns ``path`` outside every published real place."""
    if not path:
        return False
    from . import _guard
    from . import paths

    implementation = _guard._implementation()
    if implementation is None:
        return False
    active_here = implementation.fence_active()
    inherited = not implementation.STATE.clean and paths.running_under_pytest() is not None
    if not active_here and not inherited:
        return False
    resolved = implementation.resolved(path)
    return resolved is not None and not implementation.guarding(
        resolved, implementation.STATE.places)


def _resolved(path: str | os.PathLike[str]) -> str | None:
    try:
        from ._guard_impl import resolved

        return resolved(path)
    except (OSError, TypeError, ValueError):
        return None


def _same(left: str, right: str | None) -> bool:
    return right is not None and _key(left) == _key(right)


def _key(path: str) -> str:
    from ._guard_impl import _key

    return _key(path)


def _within(path: str, root: str) -> bool:
    from ._guard_impl import _within

    return _within(path, root)


def _version(conn) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def _db_path(conn) -> str:
    for _seq, name, file in conn.execute("PRAGMA database_list"):
        if name == "main":
            return file or ""
    return ""


__all__ = ["OWNER_TABLE"]
