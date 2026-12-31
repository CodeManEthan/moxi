"""Fill the older sessions index, one detached process per configured folder."""

from __future__ import annotations

import argparse
import hashlib
import os
import sqlite3
import stat
import sys
import time
import uuid
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from functools import cache
from itertools import batched
from pathlib import Path, PurePosixPath

from moxi import files, proc, store
from moxi.config import ConfigError

from . import archived, archives, catalog, cloud, codex
from .archived import ArchiveKey, FileRecord
from .errors import Unreadable
from .find import Listed, _list_dir
from .shape import CLAUDE, CODEX, UNKNOWN
from .source import ARCHIVE

_BATCH_SIZE = 128
_WINDOWS_READERS = 4
_PROGRESS_S = 5
_LOCK_WAIT_S = 2
_EMPTY = "the folder is empty and still has sessions in the index"
_START_FAILED = "the walk could not start"
_RECALL_ON_DATA_ACCESS = 0x00400000
_DATALESS = 0x40000000


def _windows_offline(st: os.stat_result) -> bool:
    return bool(getattr(st, "st_file_attributes", 0)
                & (stat.FILE_ATTRIBUTE_OFFLINE | _RECALL_ON_DATA_ACCESS))


def _mac_offline(st: os.stat_result) -> bool:
    return bool(getattr(st, "st_flags", 0) & _DATALESS)


def _not_downloaded(st: os.stat_result) -> bool:
    if sys.platform == "win32":
        return _windows_offline(st)
    if sys.platform == "darwin":
        return _mac_offline(st)
    return False


def check_file_data(path: str, st: os.stat_result | None = None) -> None:
    """Try reading a marked file when it is opened on request. A metadata lookup
    that fails leaves the regular reader to report its own error."""
    if st is None:
        try:
            st = os.stat(path)
        except OSError:
            return
    if not _not_downloaded(st):
        return
    try:
        with open(path, "rb") as fh:
            if fh.read(1):
                return
    except OSError:
        pass
    raise Unreadable(f"{path} is not on this disk. Download the file or make it available "
                     "offline, then try again.") from None


def _lock_path(key: ArchiveKey) -> Path:
    identity = f"{key.harness}\0{os.path.normcase(key.root)}"
    digest = hashlib.sha256(os.fsencode(identity)).hexdigest()
    return archived.path().with_name(f"archivewalk-{digest}.lock")


def start_due(keys: Sequence[ArchiveKey]) -> tuple[int, ...]:
    """Reconcile the folder list and start each due walk. Opens no archive folder.

    The reservation covers the time between spawning the child and its first update.
    The child holds its own lock throughout the walk, even if it stops making progress.
    """
    changed = archived.sync_archives(keys)
    if not keys:
        return ()
    started = []
    with closing(archived.connect()) as conn:
        for key in keys:
            now = time.time()
            if not archived.archive_state(conn, key).due(now, changed=changed):
                continue
            walk_id = uuid.uuid4().hex
            with store.transaction(conn):
                state = archived.archive_state(conn, key)
                now = time.time()
                if not state.due(now, changed=changed) or files.lock_held(_lock_path(key)):
                    continue
                if not archived.reserve_walk(conn, key, walk_id, now):
                    continue
            argv = [sys.executable, "-P", "-m", "moxi_sessions.archivewalk",
                    "--", key.harness, key.root, walk_id]
            try:
                started.append(proc.spawn(argv, detached=True))
            except (OSError, ValueError):
                archived.finish_walk(conn, key, walk_id, reason=_START_FAILED)
    return tuple(started)


class _Superseded(Exception):
    """The folder was removed or its reservation changed."""


def _run(key: ArchiveKey, walk_id: str) -> None:
    try:
        with files.lock(_lock_path(key), timeout_s=_LOCK_WAIT_S), closing(archived.connect()) as conn:
            if archived.archive_state(conn, key).walk_id != walk_id:
                return
            try:
                _walk(conn, key, walk_id)
            except _Superseded:
                return
            except (ConfigError, OSError, ValueError) as exc:
                archived.finish_walk(conn, key, walk_id, reason=str(exc))
    except files.LockTimeout:
        # The holder finishes its own walk. This attempt never reads the folder.
        return


def _walk(conn: sqlite3.Connection, key: ArchiveKey, walk_id: str) -> None:
    old = archived.file_records(conn, key)
    reason = _offline_reason(key, has_rows=bool(old))
    if reason is not None:
        archived.finish_walk(conn, key, walk_id, reason=reason)
        return

    batch: list[FileRecord] = []
    read_count = 0
    last_progress = time.monotonic()

    def flush() -> None:
        nonlocal last_progress
        if not archived.write_batch(conn, key, walk_id, batch, read_count, time.time()):
            raise _Superseded
        batch.clear()
        last_progress = time.monotonic()

    def on_progress() -> None:
        if time.monotonic() - last_progress >= _PROGRESS_S:
            flush()

    root = Path(key.root)
    # The walk uses no facts from Codex's imports file.
    imports = codex.Imports("", None) if key.harness == CODEX else None
    listing, _ = _list_dir(key.harness, root, since=None, heads=False, imports=imports,
                           shadow=frozenset(), held_in=ARCHIVE,
                           file_is_offline=_not_downloaded, on_progress=on_progress)
    if not listing.ok or any(part == "." for part, _ in listing.unreadable):
        archived.finish_walk(conn, key, walk_id,
                             reason=listing.reason or "the folder could not be listed")
        return
    if listing.empty and old:
        archived.finish_walk(conn, key, walk_id, reason=_EMPTY)
        return

    unreadable = {part for part, _ in listing.unreadable}
    unread_agents = {parts[:2] for part in unreadable
                     if len(parts := PurePosixPath(part).parts) == 2 or
                     (len(parts) >= 3 and parts[2] == "subagents")}
    agents = Counter(PurePosixPath(item.rel_path).parts[:2]
                     for item in listing if item.kind == "subagent")
    unseen = set(old)
    work_dirs: dict[str, bool] = {}
    for item, record in _file_records(listing, old, imports):
        path = item.rel_path
        unseen.discard(path)
        if not record.complete and not record.not_downloaded:
            unreadable.add(path)
        agent_dir = PurePosixPath(path).with_suffix("")
        if key.harness == CLAUDE:
            agent_count = (None if agent_dir.parts in unread_agents
                           else agents[agent_dir.parts])
            record = replace(record, subagents=agent_count)
        if record.work_dir is not None:
            if record.work_dir not in work_dirs:
                work_dirs[record.work_dir] = os.path.isdir(record.work_dir)
            record = replace(record, work_dir_exists=work_dirs[record.work_dir])
        if record != old.get(path):
            batch.append(record)
        read_count += 1
        if len(batch) >= _BATCH_SIZE:
            flush()
        else:
            on_progress()
    flush()

    reason = _offline_reason(key, has_rows=bool(old or read_count))
    remove = () if reason is not None else (p for p in unseen if not _under(p, unreadable))
    archived.finish_walk(conn, key, walk_id, remove=remove, reason=reason,
                         unreadable_count=len(unreadable))


def _offline_reason(key: ArchiveKey, *, has_rows: bool) -> str | None:
    answer = archives.archive_answers((key.root,), fresh=True)[key.root]
    if not answer.ok:
        return answer.reason or "the folder did not answer"
    return _EMPTY if answer.empty and has_rows else None


def _under(path: str, unreadable: set[str]) -> bool:
    parts = PurePosixPath(path)
    return path in unreadable or any(parent.as_posix() in unreadable for parent in parts.parents)


def _file_records(listing: Iterable[Listed], old: dict[str, FileRecord],
                  imports: codex.Imports | None) -> Iterator[tuple[Listed, FileRecord]]:
    is_pull_cwd = cache(cloud.is_pull_cwd)

    def read(item: Listed) -> tuple[Listed, FileRecord]:
        return item, _file_record(item, old.get(item.rel_path), imports, is_pull_cwd)

    items = (item for item in listing if item.kind != "subagent")
    if sys.platform != "win32":
        yield from map(read, items)
        return
    # Windows can take several milliseconds on the first open of each transcript.
    # Overlap those waits within this child. The walk thread alone writes the index.
    with ThreadPoolExecutor(max_workers=_WINDOWS_READERS) as readers:
        for group in batched(items, _BATCH_SIZE):
            yield from readers.map(read, group)


def _file_record(item: Listed, kept: FileRecord | None, imports: codex.Imports | None,
                 is_pull_cwd: Callable[[str], bool]) -> FileRecord:
    record = FileRecord(item.rel_path, item.source.session_id, item.size, item.mtime_ns)
    if item.compressed:
        return replace(record, kind=archived.COMPRESSED, complete=True)
    if (kept is not None and kept.complete
            and (kept.size, kept.mtime_ns) == (item.size, item.mtime_ns)):
        if kept.not_downloaded == item.not_downloaded:
            return kept
        return replace(kept, not_downloaded=item.not_downloaded)
    if item.not_downloaded:
        return replace(record, not_downloaded=True)
    head = catalog.read_head(item, imports)
    if head is None or head.size != item.size or (item.ino and head.ino != item.ino):
        return replace(kept or record, size=item.size, mtime_ns=item.mtime_ns,
                       complete=False, not_downloaded=False)

    if (item.source.harness == CLAUDE and head.work_dir is not None
            and cloud.may_hold_pull_copies(PurePosixPath(record.path).parts[0])
            and is_pull_cwd(head.work_dir)):
        return replace(record, kind=archived.PULLED, complete=True)
    if head.spawn is not None and head.spawn is not UNKNOWN:
        parent = head.spawn.parent_thread_id
        return replace(record, kind=archived.SPAWNED, complete=True,
                       parent_id=parent if isinstance(parent, str) else None)
    tail = catalog.read_tail(item, program=head.by_program)
    return replace(record, work_dir=head.work_dir, started=head.started,
                   by_program=head.by_program, name=(tail.name if tail else None) or head.name,
                   model=tail.model if tail else None, last_at=tail.last_at if tail else None,
                   complete=tail is not None and tail.complete and head.spawn is not UNKNOWN)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("harness", choices=(CLAUDE, CODEX))
    parser.add_argument("root")
    parser.add_argument("walk_id")
    args = parser.parse_args()
    _run(ArchiveKey(args.harness, args.root), args.walk_id)


if __name__ == "__main__":
    main()
