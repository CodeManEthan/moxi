"""The private SQLite store for Tracker."""

from pathlib import Path

from moxi import files, paths, store

from .module import STORES

# The first version records the schema version without any application tables.
_SCHEMA = ("",)


def store_path() -> Path:
    return paths.Layout("tracker").data_dir() / STORES["reports"]["path"]


def privacy_issue(path: Path) -> Path | None:
    """Find the first store path that exists and fails the owner-only check."""
    sidecars = (path.with_name(path.name + suffix) for suffix in ("-wal", "-shm"))
    for candidate in (path.parent, path, *sidecars):
        try:
            candidate.stat()
        except FileNotFoundError:
            continue
        except OSError:
            return candidate
        if not files.is_private(candidate):
            return candidate
    return None


def open_store():
    """Create or open the store and bring its schema up to date. The caller closes it."""
    path = store_path()
    files.private_dir(path.parent)
    if problem := privacy_issue(path):
        raise store.StoreError(f"{problem} is not private. Run moxi doctor tracker.")
    conn = store.connect(path)
    try:
        store.migrate(conn, _SCHEMA)
    except BaseException:
        conn.close()
        raise
    return conn
