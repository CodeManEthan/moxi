"""Read-only import of split usage stores into the canonical account-aware stores.

The source stores are opened in SQLite read-only mode.  Ownership is proved from a
source root (or a unique indexed session join for a reading); the directory containing
the source store is never evidence. Existing canonical rows win every duplicate.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import accounts, index, readings, store


@dataclass(frozen=True, slots=True)
class ImportResult:
    files: int = 0
    requests: int = 0
    cursors: int = 0
    readings: int = 0
    unattributed_readings: int = 0
    duplicate_files: int = 0
    duplicate_readings: int = 0


def import_state(source_state: str | Path, *, env: Mapping[str, str] | None = None,
                 ) -> ImportResult:
    """Import ``SOURCE/usage/{index,readings}.db`` when present."""
    usage = Path(source_state) / "usage"
    return import_stores(index_source=usage / store.INDEX_FILE,
                         readings_source=usage / readings.FILE, env=env)


def import_stores(*, index_source: str | Path | None = None,
                  readings_source: str | Path | None = None,
                  env: Mapping[str, str] | None = None) -> ImportResult:
    """Import the supplied old stores into the canonical stores selected by ``env``.

    Missing source files are skipped. A source equal to its destination is refused.
    The caller may rerun the import: canonical file and reading identities win.
    """
    index_path = None if index_source is None else Path(index_source)
    reading_path = None if readings_source is None else Path(readings_source)
    if index_path is not None and _same(index_path, store.index_path(env)):
        raise ValueError("the source index is the canonical index")
    if reading_path is not None and _same(reading_path, readings.path(env)):
        raise ValueError("the source readings store is the canonical readings store")
    configured = accounts.all_accounts(env=env)
    result = ImportResult()
    if index_path is not None and index_path.exists():
        result = _import_index(index_path, configured, env, result)
    if reading_path is not None and reading_path.exists():
        result = _import_readings(reading_path, configured, env, result)
    return result


def _import_index(source_path: Path, configured: list[accounts.UsageAccount],
                  env: Mapping[str, str] | None, result: ImportResult) -> ImportResult:
    import moxi.store

    source = _read_only(source_path)
    target = store.open_index(env=env)
    added_files = added_requests = added_cursors = duplicates = 0
    try:
        source.row_factory = sqlite3.Row
        source_columns = _columns(source, "files")
        if not source_columns:
            return result
        target_columns = set(store.FILE_COLUMNS)
        touched: set[int] = set()
        lane_by_source: dict[str, str] = {}
        with moxi.store.transaction(target):
            for old in source.execute("SELECT * FROM files ORDER BY id"):
                owner, root = _file_owner(old, source_columns, configured, env)
                path = str(old["path"])
                part = str(old["part"] or "")
                duplicate = target.execute(
                    "SELECT id FROM files WHERE harness = ? AND path = ? AND part = ?",
                    (old["harness"], path, part)).fetchone()
                if duplicate is not None:
                    duplicates += 1
                    continue
                lane = (_lane(owner) if owner is not None
                        else f"import:{old['lane']}")
                if owner is not None:
                    lane_by_source[str(old["lane"])] = lane
                fields = {name: old[name] for name in source_columns & target_columns
                          if name not in {"lane", "path", "part", "source_root",
                                          "usage_account_id"}}
                fields.update(source_root=root,
                              usage_account_id=None if owner is None else owner.id)
                file_id = store.upsert_file(target, lane=lane, path=path, part=part,
                                            touched=touched, **fields)
                added_files += 1
                added_requests += _copy_requests(source, target, int(old["id"]), file_id,
                                                 touched)
                _copy_loads(source, target, int(old["id"]), file_id, touched)
                _copy_marks(source, target, int(old["id"]), file_id)
                _copy_prompts(source, target, int(old["id"]), file_id)
            if _table(source, "meta"):
                for key, value in source.execute(
                        "SELECT key, value FROM meta WHERE key LIKE 'cursor:%'"):
                    rest = str(key)[len("cursor:"):]
                    old_lane = next((name for name in sorted(lane_by_source,
                                                             key=len, reverse=True)
                                     if rest.startswith(name + ":")), None)
                    if old_lane is None:
                        continue
                    lane = lane_by_source[old_lane]
                    path = rest[len(old_lane) + 1:]
                    store.set_meta(target, f"cursor:{lane}:{path}", value)
                    added_cursors += 1
            store.claim(target, touched)
    finally:
        source.close()
        target.close()
    return ImportResult(files=result.files + added_files,
                        requests=result.requests + added_requests,
                        cursors=result.cursors + added_cursors,
                        readings=result.readings,
                        unattributed_readings=result.unattributed_readings,
                        duplicate_files=result.duplicate_files + duplicates,
                        duplicate_readings=result.duplicate_readings)


def _copy_requests(source_conn: sqlite3.Connection, target_conn: sqlite3.Connection,
                   old_file: int, new_file: int, touched: set[int]) -> int:
    source_columns = _columns(source_conn, "requests")
    if not source_columns:
        return 0
    wanted = [name for name in store.RequestRow._fields if name in source_columns]
    out = []
    for row in source_conn.execute(
            f"SELECT {', '.join(wanted)} FROM requests WHERE file_id = ?", (old_file,)):
        values = dict(zip(wanted, row, strict=True))
        values.setdefault("context_window", None)
        for name in store.RequestRow._fields:
            if name not in values:
                values[name] = 0 if name in {"sidechain", "synthetic", "carried"} else None
        out.append(store.RequestRow(**values))
    return store.upsert_requests(target_conn, new_file, out, touched=touched)


def _copy_loads(source_conn: sqlite3.Connection, target_conn: sqlite3.Connection,
                old_file: int, new_file: int, touched: set[int]) -> None:
    if not _table(source_conn, "loads"):
        return
    rows = [store.LoadRow(*row) for row in source_conn.execute(
        f"SELECT {', '.join(store.LOAD_COLUMNS)} FROM loads WHERE file_id = ?",
        (old_file,))]
    store.upsert_loads(target_conn, new_file, rows, touched=touched)


def _copy_marks(source_conn: sqlite3.Connection, target_conn: sqlite3.Connection,
                old_file: int, new_file: int) -> None:
    if not _table(source_conn, "marks"):
        return
    rows = [store.MarkRow(*row) for row in source_conn.execute(
        "SELECT seq, kind, ts, trigger, pre_tokens FROM marks WHERE file_id = ?",
        (old_file,))]
    store.upsert_marks(target_conn, new_file, rows)


def _copy_prompts(source_conn: sqlite3.Connection, target_conn: sqlite3.Connection,
                  old_file: int, new_file: int) -> None:
    if not _table(source_conn, "prompts"):
        return
    store.add_prompts(target_conn, new_file,
                      (row[0] for row in source_conn.execute(
                          "SELECT turn_id FROM prompts WHERE file_id = ?", (old_file,))))


def _import_readings(source_path: Path, configured: list[accounts.UsageAccount],
                     env: Mapping[str, str] | None, result: ImportResult) -> ImportResult:
    source = _read_only(source_path)
    target = readings.open_store(env)
    added = unattributed = duplicates = 0
    try:
        source.row_factory = sqlite3.Row
        columns = _columns(source, "readings")
        if not columns:
            return result
        target_index = store.open_index(env=env)
        try:
            session_roots = _session_roots(target_index)
            verified = _verified_roots(target_index)
        finally:
            target_index.close()
        insert_columns = list(readings.Reading._fields)
        sql = (f"INSERT OR IGNORE INTO readings ({', '.join(insert_columns)}) VALUES "
               f"({', '.join('?' * len(insert_columns))})")
        imported: list[tuple[int, readings.Reading, accounts.UsageAccount]] = []
        target.execute("BEGIN IMMEDIATE")
        try:
            for old in source.execute("SELECT * FROM readings ORDER BY id"):
                owner, root = _reading_owner(old, columns, configured, session_roots,
                                             verified, env)
                stable = (old["harness"], old["limit_id"], old["window_minutes"],
                          old["observed_at"], old["source"], old["session_id"])
                duplicate = target.execute(
                    "SELECT 1 FROM readings WHERE harness = ? AND limit_id = ? "
                    "AND window_minutes IS ? AND observed_at = ? AND source = ? "
                    "AND session_id IS ? LIMIT 1", stable).fetchone()
                if duplicate is not None:
                    duplicates += 1
                    continue
                values = {name: old[name] for name in columns & set(insert_columns)}
                values["source_root"] = root
                values["usage_account_id"] = None if owner is None else owner.id
                values["plan_epoch_id"] = None
                row = readings.Reading(**values)
                [row] = readings.without_span_accounts(target, [row])
                if row.usage_account_id is None:
                    owner = None        # no owner, or a reading inside a sign-in span
                cursor = target.execute(sql, tuple(row))
                added += cursor.rowcount
                if cursor.rowcount and owner is not None:
                    imported.append((int(cursor.lastrowid), row, owner))
                if owner is None:
                    unattributed += 1
            groups: dict[tuple[str, float, str, str | None],
                         list[tuple[int, readings.Reading, accounts.UsageAccount]]] = {}
            for item in imported:
                row = item[1]
                key = (item[2].id, row.observed_at, row.source, row.session_id)
                groups.setdefault(key, []).append(item)
            for group in groups.values():
                rows = [item[1] for item in group]
                observed_at = max(row.observed_at for row in rows)
                detected = accounts.detected_plan(rows, observed_at=observed_at)
                epoch_id, _ = readings.sync_plan_epoch(
                    target, group[0][2], detected, observed_at=observed_at)
                target.executemany("UPDATE readings SET plan_epoch_id = ? WHERE id = ?",
                                   [(epoch_id, item[0]) for item in group])
            target.execute("COMMIT")
        except BaseException:
            target.execute("ROLLBACK")
            raise
    finally:
        source.close()
        target.close()
    return ImportResult(files=result.files, requests=result.requests,
                        cursors=result.cursors, readings=result.readings + added,
                        unattributed_readings=result.unattributed_readings + unattributed,
                        duplicate_files=result.duplicate_files,
                        duplicate_readings=result.duplicate_readings + duplicates)


def _file_owner(row: sqlite3.Row, columns: set[str],
                configured: list[accounts.UsageAccount],
                env: Mapping[str, str] | None,
                ) -> tuple[accounts.UsageAccount | None, str | None]:
    carried = row["source_root"] if "source_root" in columns else None
    if carried:
        root = accounts.normalize(carried, env)
        return _match(str(row["harness"]), root, configured), root
    path = accounts.normalize(str(row["path"]), env)
    matches = [account for account in configured if account.harness == row["harness"]
               and _under(path, account.source_root)]
    return ((matches[0], matches[0].source_root) if len(matches) == 1 else (None, None))


def _reading_owner(row: sqlite3.Row, columns: set[str],
                   configured: list[accounts.UsageAccount],
                   session_roots: dict[tuple[str, str], set[str]],
                   verified: dict[str, set[str]], env: Mapping[str, str] | None,
                   ) -> tuple[accounts.UsageAccount | None, str | None]:
    carried = row["source_root"] if "source_root" in columns else None
    if carried:
        root = accounts.normalize(carried, env)
        return _match(str(row["harness"]), root, configured), root
    session_id = row["session_id"] if "session_id" in columns else None
    roots = session_roots.get((str(row["harness"]), str(session_id)), set())
    if len(roots) == 1:
        root = next(iter(roots))
        return _match(str(row["harness"]), root, configured), root
    proven = verified.get(str(row["harness"]), set())
    harness_accounts = [account for account in configured
                        if account.harness == row["harness"]]
    if len(proven) == 1 and len(harness_accounts) == 1:
        root = next(iter(proven))
        if harness_accounts[0].source_root == root:
            return harness_accounts[0], root
    return None, None


def _session_roots(conn: sqlite3.Connection) -> dict[tuple[str, str], set[str]]:
    out: dict[tuple[str, str], set[str]] = {}
    for harness, session_id, root in conn.execute(
            "SELECT harness, session_id, source_root FROM files "
            "WHERE session_id IS NOT NULL AND source_root IS NOT NULL"):
        out.setdefault((harness, session_id), set()).add(root)
    return out


def _verified_roots(conn: sqlite3.Connection) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for harness, root in conn.execute(
            "SELECT DISTINCT harness, source_root FROM files "
            "WHERE source_root IS NOT NULL AND usage_account_id IS NOT NULL"):
        out.setdefault(harness, set()).add(root)
    return out


def _lane(account: accounts.UsageAccount) -> str:
    return account.harness if not account.configured else f"account:{account.id}"


def _match(harness: str, root: str,
           configured: list[accounts.UsageAccount]) -> accounts.UsageAccount | None:
    found = [account for account in configured
             if account.harness == harness and account.source_root == root]
    return found[0] if len(found) == 1 else None


def _under(path: str, root: str) -> bool:
    import os

    try:
        return os.path.commonpath((path, root)) == root
    except ValueError:
        return False


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _table(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                        (name,)).fetchone() is not None


def _read_only(path: Path) -> sqlite3.Connection:
    import moxi.store

    return moxi.store.connect_read_only(path)


def _same(one: Path, two: Path) -> bool:
    try:
        return one.resolve() == two.resolve()
    except OSError:
        return False


__all__ = ["ImportResult", "import_state", "import_stores"]
