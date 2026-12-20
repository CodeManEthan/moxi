"""Owned scratch folders for launches and queue jobs: marker reading, removal checks,
trash log retry, the `scratch` timer, and the `scratch list` / `scratch remove` verbs.

Each launch or queue job gets one folder directly under `<launcher cache dir>/scratch/`,
marked with `.moxi-scratch` JSON naming its owner, its own folder name, this machine's
host and when it was made. This module reads those folders and removes one only when
every check holds, read in order, the first that fails keeping the folder:

- D0. Every record was read: the launcher's store opens read-only without creating it,
  and both the launches and queue tables are readable. While it is missing or unreadable,
  nothing is removed.
- D1. Place: a real directory directly under the resolved scratch root, on the root's
  device, not a symbolic link or reparse point, with no nested mount, entry on another
  device or junction inside it.
- D2. Marker: `.moxi-scratch` is a regular file (not a link or reparse point) that parses
  as the launcher's marker, was made on this host and names this folder.
- D3. Owner ended: by the launcher's own end reading (`live.alive`, `tick.waiter_alive`,
  `waiter.ended_event`, `tick.SPAWN_GRACE_S`): a queue job row matching `seq`, `job_id`
  and `created_at` in an ended state (a `running` job with an ended-by-hand mark has not
  ended), or a launch row with an `ended` event, in state `failed`, whose recorded process
  or endpoint is gone (with neither process nor recorded waiter alive), or left `spawning`
  with no pid past the spawn grace. A missing row never counts as an end: it is kept and
  listed as `owner gone`.
- D4. Keep: the owner's end is older than `scratch.done_keep_days` for a `done` queue job
  or `scratch.keep_days` for every other end.
- D5. Quiet: the marker was written more than `scratch.quiet_hours` ago and nothing under
  the folder changed since (`moxi.owned.changed_since`).
- D6. Not in use: no process of the user's has its working folder, an open file, a mapped
  file, an argument word or an environment value at or under the place
  (`moxi.owned.Processes`).

Just before each removal the sweep reads D0, D5 and D6 again, then D1 and D2, so a file
written or a process started in between keeps the folder. Removal renames the folder into
`<launcher cache dir>/trash/<folder name>` and deletes it there through `moxi.owned`,
logging each rename and delete to `STATE/launcher/scratch-sweep.jsonl` (`moxi.owned.TrashLog`)
so an unfinished trash entry is retried on a later run.

The sweep runs on its own unswitched 15-minute timer, `scratch` (`moxi-launcher-scratch`),
reading `scratch.enabled` itself and doing nothing while it is off. One run at a time
holds `STATE/launcher/scratch.lock`, and no removal starts once `TIME_LIMIT_S` (120 s)
have passed since the run began.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sqlite3
import stat
import sys
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from moxi import exit as codes
from moxi import files, owned, paths, times
from moxi import store as core_store

MODULE = "launcher"
TIMER = "scratch"
COMMAND = "moxi-launcher-scratch"
EVERY = "15m"

#: Subfolder names under the launcher's cache directory.
SCRATCH_DIR = "scratch"
TRASH_DIR = "trash"
#: Marker file written inside every owned scratch folder.
MARKER_NAME = ".moxi-scratch"
#: Lock and sweep log files in the launcher's state directory.
LOCK_FILE = "scratch.lock"
LOG_FILE = "scratch-sweep.jsonl"
LOG_MAX_BYTES = owned.TRASH_LOG_MAX_BYTES

#: A run starts no removal once this many seconds have passed since it began.
TIME_LIMIT_S = 120.0
#: A removable folder waiting longer than this is reported by doctor.
OVERDUE_S = 86400.0

#: Marker owner kinds.
KIND_JOB = "job"
KIND_LAUNCH = "launch"
KINDS = (KIND_JOB, KIND_LAUNCH)

#: Settings bounds and defaults.
KEEP_DAYS = (0, 30)
KEEP_DAYS_DEFAULT = 3
DONE_KEEP_DAYS = (0, 30)
DONE_KEEP_DAYS_DEFAULT = 0
QUIET_HOURS = (1, 48)
QUIET_HOURS_DEFAULT = 1

#: Folder fates.
REMOVABLE = "removable"
REMOVED = "removed"
KEPT = "kept"
LEFT = "left"

#: Owner states shown in `scratch list`.
STATE_RUNNING = "running"
STATE_ENDED = "ended"
STATE_OWNER_GONE = "owner gone"
STATE_NOT_OURS = "not ours"
STATE_UNKNOWN = "unknown"

#: Check codes.
D0 = "D0"
D1 = "D1"
D2 = "D2"
D3 = "D3"
D4 = "D4"
D5 = "D5"
D6 = "D6"
REMOVAL = "removal"


class ScratchBusy(Exception):
    """Another scratch sweep holds the lock."""

    code = "busy"
    exit_code = codes.TEMPFAIL

    def __init__(self, holder: int | None):
        who = f"pid {holder}" if holder else "another process"
        self.holder = holder
        self.problem = f"another scratch sweep is running ({who})"
        self.hint = "try again in a moment"
        super().__init__(self.problem)


# -- timer and paths ---------------------------------------------------------------------


def declared() -> dict[str, dict[str, dict[str, object]]]:
    """The scratch sweep timer as a run-time declaration: no switch, so it runs whether
    the queue is on or off and reads `scratch.enabled` itself."""
    return {"timers": {TIMER: {
        "command": COMMAND,
        "every": EVERY,
        "doc": "remove ended launches' and queue jobs' scratch folders once their keep "
               "and quiet time pass",
    }}}


def scratch_root(env: Mapping[str, str] | None = None) -> Path:
    """The fixed root of the launcher's owned scratch folders: `<cache dir>/scratch`."""
    return paths.Layout(MODULE).cache_dir(env) / SCRATCH_DIR


def trash_dir(env: Mapping[str, str] | None = None) -> Path:
    """Where removed scratch folders are renamed before deletion: `<cache dir>/trash`."""
    return paths.Layout(MODULE).cache_dir(env) / TRASH_DIR


def log_file(env: Mapping[str, str] | None = None) -> Path:
    """The sweep's JSON lines trash log in the launcher's state directory."""
    return paths.Layout(MODULE).state_dir(env) / LOG_FILE


def lock_path(env: Mapping[str, str] | None = None) -> Path:
    """The lock a sweep run holds, in the launcher's state directory."""
    return paths.Layout(MODULE).state_dir(env) / LOCK_FILE


def trash_log(env: Mapping[str, str] | None = None) -> owned.TrashLog:
    """The trash directory and sweep log shared with `moxi.owned`."""
    return owned.TrashLog(trash_dir(env), log_file(env), LOG_MAX_BYTES)


def host() -> str:
    """This machine's host name, as scratch markers record it."""
    return socket.gethostname()


def job_dir_name(seq: int, created_at: str) -> str:
    """The folder name of queue job `seq` created at `created_at` (microseconds as
    digits): `job-<seq>-<digits>`."""
    return f"job-{seq}-{_created_digits(created_at)}"


def launch_dir_name(request_id: str) -> str:
    """The folder name of a non-queue launch: `launch-<request_id>`."""
    return f"launch-{request_id}"


def _created_digits(created_at: str) -> str:
    moment = _parse_iso(created_at)
    if moment is None:
        return "".join(ch for ch in created_at if ch.isdigit())
    return moment.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S%f")  # noqa: MX7 -- folder name digits from stored UTC stamp


# -- settings ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Settings:
    """The scratch sweep settings, clamped to their declared ranges."""

    enabled: bool = True
    keep_days: int = KEEP_DAYS_DEFAULT
    done_keep_days: int = DONE_KEEP_DAYS_DEFAULT
    quiet_hours: int = QUIET_HOURS_DEFAULT


def _clamp(value: object, bounds: tuple[int, int], default: int) -> int:
    if isinstance(value, bool):
        return default
    try:
        number = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return max(bounds[0], min(bounds[1], number))


def settings_of(found: Mapping[str, Any]) -> Settings:
    """The scratch sweep settings from the launcher's config mapping."""
    def get(key: str) -> Any:
        for name in (f"scratch.{key}", key):
            try:
                value = found[name]
            except (KeyError, TypeError):
                continue
            if value is not None:
                return value
        return None

    enabled = get("enabled")
    return Settings(
        enabled=True if enabled is None else enabled is True,
        keep_days=_clamp(get("keep_days"), KEEP_DAYS, KEEP_DAYS_DEFAULT),
        done_keep_days=_clamp(get("done_keep_days"), DONE_KEEP_DAYS,
                              DONE_KEEP_DAYS_DEFAULT),
        quiet_hours=_clamp(get("quiet_hours"), QUIET_HOURS, QUIET_HOURS_DEFAULT),
    )


def read_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Read the scratch sweep settings from the launcher's config. Raises
    `moxi.config.ConfigError` when the config file can't be read."""
    from moxi.config import load

    from . import settings

    return settings_of(load(settings.MODULE, settings.schema(), env=env))


# -- time helpers ------------------------------------------------------------------------


def _now() -> float:
    return time.time()


def _monotonic() -> float:
    return time.monotonic()


def _parse_iso(text: object) -> datetime | None:
    if not isinstance(text, str) or not text.strip():
        return None
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        return None
    return moment.astimezone(timezone.utc)


def _epoch(text: object) -> float | None:
    moment = _parse_iso(text)
    return None if moment is None else moment.timestamp()


def _iso(epoch_s: float) -> str:
    moment = datetime.fromtimestamp(epoch_s, timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.%fZ")  # noqa: MX7 -- a stored UTC stamp


# -- marker reading (D2) -----------------------------------------------------------------


@dataclass(frozen=True)
class Marker:
    """A parsed `.moxi-scratch` marker."""

    kind: str
    name: str
    host: str
    made_at: str
    made_at_s: float
    seq: int | None = None
    job_id: str | None = None
    created_at: str | None = None
    request_id: str | None = None

    def owner_fields(self, *, owner_gone: bool = False) -> dict[str, Any]:
        """Owner fields written into the trash log."""
        if self.kind == KIND_JOB:
            fields: dict[str, Any] = {
                "kind": KIND_JOB,
                "seq": self.seq,
                "job_id": self.job_id,
                "created_at": self.created_at,
            }
        else:
            fields = {"kind": KIND_LAUNCH, "request_id": self.request_id}
        if owner_gone:
            fields["owner_gone"] = True
        return fields

    def owner_json(self, *, agent: str | None = None) -> dict[str, Any]:
        """Owner object for `--json` output."""
        if self.kind == KIND_JOB:
            return {"kind": KIND_JOB, "seq": self.seq, "job_id": self.job_id,
                    "created_at": self.created_at}
        return {"kind": KIND_LAUNCH, "request_id": self.request_id, "agent": agent}

    def owner_label(self, *, agent: str | None = None) -> str:
        """Human-readable owner description."""
        if self.kind == KIND_JOB:
            return f"job {self.job_id} (seq {self.seq})"
        if agent:
            return f"launch {self.request_id} ({agent})"
        return f"launch {self.request_id}"


@dataclass(frozen=True)
class Kept:
    """Why a check kept a scratch entry."""

    place: Path
    check: str
    why: str
    users: tuple[str, ...] = ()

    def line(self) -> str:
        listed = (f" ({', '.join(self.users[:10])}"
                  f"{', ...' if len(self.users) > 10 else ''})") if self.users else ""
        return f"{self.check}: {self.why}{listed}"


def read_marker(place: Path, *, expected_host: str | None = None) -> Marker | Kept:
    """D2: read and validate `<place>/.moxi-scratch` without following links."""
    marker_path = place / MARKER_NAME
    try:
        found = os.lstat(marker_path)
    except FileNotFoundError:
        return Kept(place, D2, f"missing {MARKER_NAME} marker")
    except OSError as exc:
        return Kept(place, D2, f"{MARKER_NAME} can't be read: {exc.strerror or exc}")
    if stat.S_ISLNK(found.st_mode) or owned.is_reparse_point(found):
        return Kept(place, D2, f"{MARKER_NAME} is a link or reparse point")
    if not stat.S_ISREG(found.st_mode):
        return Kept(place, D2, f"{MARKER_NAME} is not a regular file")
    try:
        raw = marker_path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return Kept(place, D2, f"{MARKER_NAME} can't be parsed: {exc}")
    if not isinstance(data, dict):
        return Kept(place, D2, f"{MARKER_NAME} is not a JSON object")
    kind = data.get("kind")
    if kind not in KINDS:
        return Kept(place, D2, f"{MARKER_NAME} has unknown kind {kind!r}")
    name = data.get("name")
    if not isinstance(name, str) or not name:
        return Kept(place, D2, f"{MARKER_NAME} has no folder name")
    if name != place.name:
        return Kept(place, D2, f"{MARKER_NAME} names {name!r}, not {place.name!r}")
    marker_host = data.get("host")
    if not isinstance(marker_host, str) or not marker_host:
        return Kept(place, D2, f"{MARKER_NAME} has no host")
    this_host = host() if expected_host is None else expected_host
    if marker_host != this_host:
        return Kept(place, D2,
                    f"{MARKER_NAME} was made on host {marker_host!r}, not {this_host!r}")
    made_at = data.get("made_at")
    made_at_s = _epoch(made_at)
    if not isinstance(made_at, str) or made_at_s is None:
        return Kept(place, D2, f"{MARKER_NAME} has invalid made_at {made_at!r}")
    if kind == KIND_JOB:
        seq = data.get("seq")
        job_id = data.get("job_id")
        created_at = data.get("created_at")
        if not isinstance(seq, int) or isinstance(seq, bool) or seq < 1:
            return Kept(place, D2, f"{MARKER_NAME} has invalid job seq {seq!r}")
        if not isinstance(job_id, str) or not job_id:
            return Kept(place, D2, f"{MARKER_NAME} has no job_id")
        if not isinstance(created_at, str) or _epoch(created_at) is None:
            return Kept(place, D2, f"{MARKER_NAME} has invalid created_at {created_at!r}")
        expected_name = job_dir_name(seq, created_at)
        if name != expected_name:
            return Kept(place, D2, f"{MARKER_NAME} name {name!r} does not match "
                        f"job name {expected_name!r}")
        return Marker(kind=KIND_JOB, name=name, host=marker_host, made_at=made_at,
                      made_at_s=made_at_s, seq=seq, job_id=job_id, created_at=created_at)
    request_id = data.get("request_id")
    if not isinstance(request_id, str) or not request_id:
        return Kept(place, D2, f"{MARKER_NAME} has no request_id")
    expected_name = launch_dir_name(request_id)
    if name != expected_name:
        return Kept(place, D2, f"{MARKER_NAME} name {name!r} does not match "
                    f"launch name {expected_name!r}")
    return Marker(kind=KIND_LAUNCH, name=name, host=marker_host, made_at=made_at,
                  made_at_s=made_at_s, request_id=request_id)


# -- D0: read-only store open ------------------------------------------------------------


@contextmanager
def _open_stores(env: Mapping[str, str] | None = None
                 ) -> Iterator[tuple[sqlite3.Connection | None, str | None]]:
    """D0: open the launcher's store read-only, never creating or migrating it, and verify
    that both the launches and queue tables can be read."""
    from . import store

    db_path = store.path(env)
    if not db_path.exists():
        yield None, f"the launcher store {db_path} does not exist"
        return
    try:
        conn = core_store.connect_read_only(db_path, timeout_s=1.0)
    except (core_store.StoreError, sqlite3.Error, OSError) as exc:
        yield None, f"the launcher store can't be read: {exc}"
        return
    try:
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        if version == 0:
            yield None, f"the launcher store {db_path} holds no schema yet"
            return
        if version > len(store.STEPS):
            yield None, (f"the launcher store is at schema version {version}, newer than "
                         f"{len(store.STEPS)}")
            return
        for table in ("launches", "events", "queue_jobs"):
            conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
    except (core_store.StoreError, sqlite3.Error, OSError) as exc:
        yield None, f"the launcher store can't be read: {exc}"
        return
    else:
        yield conn, None
    finally:
        conn.close()


# -- D1: place check ---------------------------------------------------------------------


def _check_place(place: Path, real_root: Path, root_dev: int) -> Kept | None:
    """D1: `place` is a real directory directly under `real_root`, on `root_dev`, not a
    link or reparse point, with no nested mount, other-device entry or junction."""
    if place.parent != real_root:
        return Kept(place, D1, f"it is not directly under {real_root}")
    try:
        found = os.lstat(place)
    except OSError as exc:
        return Kept(place, D1, f"it can't be read: {exc.strerror or exc}")
    if stat.S_ISLNK(found.st_mode):
        return Kept(place, D1, "it is a symbolic link")
    if owned.is_reparse_point(found):
        return Kept(place, D1, "it is a junction or reparse point")
    if not stat.S_ISDIR(found.st_mode):
        return Kept(place, D1, "it is not a directory")
    if found.st_dev != root_dev:
        return Kept(place, D1, "it is on another device than the scratch root")
    mounted = mount_points(place)
    if mounted:
        return Kept(place, D1, f"another filesystem is mounted inside it ({mounted[0]})")
    dirs_left = [place]
    while dirs_left:
        walked_dir = dirs_left.pop()
        try:
            with os.scandir(walked_dir) as entries:
                listed = list(entries)
        except OSError as exc:
            return Kept(place, D1, f"{walked_dir} can't be read: {exc.strerror or exc}")
        for entry in listed:
            try:
                entry_info = owned.entry_stat(entry)
            except OSError as exc:
                return Kept(place, D1,
                            f"{entry.path} can't be read: {exc.strerror or exc}")
            if entry_info.st_dev != root_dev:
                return Kept(place, D1, f"{entry.path} is on another device")
            if stat.S_ISDIR(entry_info.st_mode) and owned.is_reparse_point(entry_info):
                return Kept(place, D1, f"{entry.path} is a junction or mount point")
            if stat.S_ISDIR(entry_info.st_mode):
                dirs_left.append(Path(entry.path))
    return None


def mount_points(place: Path) -> list[str]:
    """Mount points listed by the system strictly inside `place`."""
    inside = str(place).rstrip(os.sep) + os.sep
    return sorted(one for one in _mount_table() if one.startswith(inside))


def _mount_table() -> list[str]:
    table = Path("/proc/self/mountinfo")
    if table.is_file():
        found = []
        for line in table.read_text(encoding="utf-8", errors="replace").splitlines():
            fields = line.split(" ")
            if len(fields) > 4:
                found.append(_unescape_mount(fields[4]))
        return found
    try:
        import psutil
    except ImportError:
        return []
    try:
        return [one.mountpoint for one in psutil.disk_partitions(all=True)]
    except Exception:  # noqa: BLE001 -- an unreadable mount table leaves the device check standing
        return []


def _unescape_mount(field: str) -> str:
    out, at = [], 0
    while at < len(field):
        if field[at] == "\\" and field[at + 1:at + 4].isdigit():
            out.append(chr(int(field[at + 1:at + 4], 8)))
            at += 4
        else:
            out.append(field[at])
            at += 1
    return "".join(out)


# -- D3: owner ended ---------------------------------------------------------------------


@dataclass(frozen=True)
class _OwnerCheck:
    state: str
    ended_at: str | None = None
    ended_at_s: float | None = None
    is_done_job: bool = False
    owner_gone: bool = False
    agent: str | None = None
    kept: Kept | None = None


def _launch_agent(row: Any) -> str | None:
    if row.identity:
        return f"{row.identity}@{row.scope}" if row.scope else str(row.identity)
    if row.child:
        return str(row.child)
    if row.preset_name:
        return str(row.preset_name)
    name = row.values.get("name")
    return str(name) if isinstance(name, str) and name else None


def _launch_alive(row: Any) -> bool:
    """Whether the launch's recorded process or claimed endpoint still runs."""
    from . import live, store

    if live.alive(row):
        return True
    if row.endpoint:
        parsed = store.parse_endpoint(row.endpoint)
        if parsed is not None and not store.endpoint_gone(row.endpoint):
            return True
    return False


def _latest_launch_time(conn: sqlite3.Connection, row: Any) -> tuple[str | None, float | None]:
    """Latest recorded timestamp for a launch whose process ended without an `ended`
    event: the max of `row.updated_at`, any event for `request_id` (including `gone`),
    and any `exits` row for `request_id`."""
    candidates: list[tuple[float, str]] = []
    for raw in (row.updated_at, row.created_at):
        val = _epoch(raw)
        if val is not None:
            candidates.append((val, raw))
    try:
        ev = conn.execute("SELECT MAX(at) FROM events WHERE request_id = ?",
                          (row.request_id,)).fetchone()
        if ev and ev[0]:
            val = _epoch(ev[0])
            if val is not None:
                candidates.append((val, str(ev[0])))
    except sqlite3.Error:
        pass
    try:
        ex = conn.execute("SELECT MAX(at) FROM exits WHERE request_id = ?",
                          (row.request_id,)).fetchone()
        if ex and ex[0]:
            val = _epoch(ex[0])
            if val is not None:
                candidates.append((val, str(ex[0])))
    except sqlite3.Error:
        pass
    if not candidates:
        return None, None
    best_s, best_text = max(candidates, key=lambda item: item[0])
    return best_text, best_s


def _check_owner(conn: sqlite3.Connection, place: Path, marker: Marker, *,
                 now: float) -> _OwnerCheck:
    """D3: check whether `marker`'s owner has ended according to the launcher's store."""
    from . import queue_store, store, tick, waiter

    if marker.kind == KIND_JOB:
        assert marker.seq is not None
        job = queue_store.get(conn, marker.seq)
        if (job is None or job.job_id != marker.job_id
                or job.created_at != marker.created_at):
            return _OwnerCheck(
                state=STATE_OWNER_GONE, owner_gone=True,
                kept=Kept(place, D3,
                          f"owner gone: no matching queue job for {marker.job_id} "
                          f"(seq {marker.seq})"))
        if job.state not in queue_store.ENDED:
            last = job.last_run or {}
            extra = " (ended by hand, awaiting settle)" if last.get("ended_by_hand") else ""
            return _OwnerCheck(
                state=STATE_RUNNING,
                kept=Kept(place, D3,
                          f"queue job {job.job_id} (seq {job.seq}) is {job.state}{extra}"))
        ended_at = job.ended_at
        ended_at_s = _epoch(ended_at)
        return _OwnerCheck(state=STATE_ENDED, ended_at=ended_at, ended_at_s=ended_at_s,
                           is_done_job=(job.state == "done"))

    assert marker.request_id is not None
    row = store.get(conn, marker.request_id)
    if row is None:
        return _OwnerCheck(
            state=STATE_OWNER_GONE, owner_gone=True,
            kept=Kept(place, D3, f"owner gone: no launch {marker.request_id} in store"))
    agent = _launch_agent(row)
    if _launch_alive(row):
        return _OwnerCheck(
            state=STATE_RUNNING, agent=agent,
            kept=Kept(place, D3, f"launch {row.request_id} is still running"))
    if tick.waiter_alive(row):
        return _OwnerCheck(
            state=STATE_RUNNING, agent=agent,
            kept=Kept(place, D3, f"launch {row.request_id}'s waiter is still running"))
    event = waiter.ended_event(conn, row.request_id)
    if event is not None:
        raw_at = event.detail.get("at") or event.at
        ended_at = str(raw_at) if raw_at else None
        return _OwnerCheck(state=STATE_ENDED, ended_at=ended_at,
                           ended_at_s=_epoch(ended_at), agent=agent)
    if row.state == "failed":
        return _OwnerCheck(state=STATE_ENDED, ended_at=row.updated_at,
                           ended_at_s=_epoch(row.updated_at), agent=agent)
    if row.pid or (row.endpoint and store.parse_endpoint(row.endpoint) is not None):
        ended_at, ended_at_s = _latest_launch_time(conn, row)
        return _OwnerCheck(state=STATE_ENDED, ended_at=ended_at, ended_at_s=ended_at_s,
                           agent=agent)
    if row.state == "spawning" and not row.pid and not row.endpoint:
        updated_s = _epoch(row.updated_at)
        if updated_s is None or (now - updated_s) < tick.SPAWN_GRACE_S:
            return _OwnerCheck(
                state=STATE_RUNNING, agent=agent,
                kept=Kept(place, D3,
                          f"launch {row.request_id} is still spawning within grace"))
        ended_s = updated_s + tick.SPAWN_GRACE_S
        return _OwnerCheck(state=STATE_ENDED, ended_at=_iso(ended_s),
                           ended_at_s=ended_s, agent=agent)
    return _OwnerCheck(
        state=STATE_RUNNING, agent=agent,
        kept=Kept(place, D3,
                  f"launch {row.request_id} ({row.state}) has no end event or "
                  "recorded process"))


# -- D4, D5, D6 --------------------------------------------------------------------------


def _check_keep(place: Path, ended_at_s: float | None, keep_days: int, *,
                now: float) -> tuple[float | None, Kept | None]:
    """D4: check that `ended_at_s` is older than `keep_days`."""
    if ended_at_s is None:
        return None, Kept(place, D4, "owner's end time could not be read")
    keep_until = ended_at_s + keep_days * 86400.0
    if now < keep_until:
        unit = "day" if keep_days == 1 else "days"
        return keep_until, Kept(
            place, D4,
            f"kept until {times.moment(keep_until)} ({keep_days} {unit} after end)")
    return keep_until, None


def _check_quiet(place: Path, marker: Marker, quiet_hours: int, *,
                 now: float) -> Kept | None:
    """D5: marker written and nothing under `place` changed within `quiet_hours`."""
    quiet_s = quiet_hours * 3600.0
    since_s = now - quiet_s
    within = f"within {quiet_hours} hour{'' if quiet_hours == 1 else 's'}"
    if marker.made_at_s > since_s:
        return Kept(place, D5,
                    f"its marker was written at {times.moment(marker.made_at)}, {within}")
    changed = owned.changed_since(place, since_s)
    if changed is not None:
        return Kept(place, D5, f"{changed} changed {within}")
    return None


def _check_in_use(place: Path, raw_place: Path,
                  processes: owned.Processes) -> Kept | None:
    """D6: no process of the user's uses `place`."""
    targets = (place,) if place == raw_place else (place, raw_place)
    users = processes.using(targets)
    if not users:
        return None
    return Kept(place, D6, "a running process uses it", tuple(users))


def _latest_entry_s(place: Path) -> float | None:
    """Latest modified/change time (modified/creation on Windows) under `place`, without
    following symlinks; None if unreadable."""
    latest: float | None = None
    left = [place]
    while left:
        at = left.pop()
        try:
            found = os.lstat(at)
        except OSError:
            return None
        if sys.platform == "win32":
            entry_s = max(found.st_mtime, getattr(found, "st_birthtime", found.st_ctime))
        else:
            entry_s = max(found.st_mtime, found.st_ctime)
        if latest is None or entry_s > latest:
            latest = entry_s
        if stat.S_ISDIR(found.st_mode) and not stat.S_ISLNK(found.st_mode):
            try:
                with os.scandir(at) as entries:
                    left += [Path(entry.path) for entry in entries]
            except OSError:
                return None
    return latest


def _removable_timing(place: Path, marker: Marker, keep_until: float | None,
                      quiet_hours: int, *, now: float,
                      quiet_passed: bool) -> tuple[float | None, bool]:
    """Compute `(removable_at_s, waited_over_day)` for an ended owner."""
    if keep_until is None:
        return None, False
    quiet_s = quiet_hours * 3600.0
    base = max(keep_until, marker.made_at_s + quiet_s)
    if not quiet_passed:
        latest = _latest_entry_s(place)
        removable_s = max(base, latest + quiet_s) if latest is not None else max(base, now)
        return removable_s, False
    # Quiet passed now: check whether anything changed after `base - quiet_s`.
    if owned.changed_since(place, base - quiet_s) is None:
        removable_s = base
    else:
        latest = _latest_entry_s(place)
        removable_s = max(base, latest + quiet_s) if latest is not None else now
    waited_over_day = (
        (now - base) > OVERDUE_S
        and owned.changed_since(place, now - quiet_s - OVERDUE_S) is None
    )
    return removable_s, waited_over_day


# -- results -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Entry:
    """One directory entry directly under the scratch root."""

    name: str
    path: Path
    fate: str
    owner_state: str
    marker: Marker | None = None
    agent: str | None = None
    ended_at: str | None = None
    removable_at: str | None = None
    kept: Kept | None = None
    owner_gone: bool = False
    not_ours: bool = False
    waited_over_day: bool = False

    def line(self) -> str:
        """One human-readable line for `scratch list` or `scratch remove`."""
        if self.not_ours:
            owner = STATE_NOT_OURS
        elif self.marker is not None:
            owner = self.marker.owner_label(agent=self.agent)
        else:
            owner = STATE_UNKNOWN
        parts = [f"{self.fate} {self.name}: {owner}"]
        if not self.not_ours:
            if self.owner_state == STATE_ENDED and self.ended_at:
                parts.append(f"ended {times.moment(self.ended_at)}")
            elif self.owner_state != STATE_UNKNOWN:
                parts.append(self.owner_state)
            if self.removable_at and self.fate in (REMOVABLE, KEPT, LEFT):
                parts.append(f"removable {times.moment(self.removable_at)}")
        if self.kept is not None:
            parts.append(self.kept.line())
        elif self.fate == LEFT:
            parts.append(f"the run passed {TIME_LIMIT_S:g} seconds, so the next run takes it")
        return "; ".join(parts)

    def as_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "path": str(self.path),
            "fate": self.fate,
            "owner": None if self.marker is None else self.marker.owner_json(agent=self.agent),
            "owner_state": self.owner_state,
            "ended_at": self.ended_at,
            "removable_at": self.removable_at,
            "check": None if self.kept is None else self.kept.check,
            "why": None if self.kept is None else self.kept.why,
            "users": [] if self.kept is None else list(self.kept.users),
            "owner_gone": self.owner_gone,
            "not_ours": self.not_ours,
            "waited_over_day": self.waited_over_day,
        }


@dataclass(frozen=True)
class Swept:
    """Outcome of a list or remove sweep."""

    enabled: bool
    removing: bool
    root_dir: Path
    entries: tuple[Entry, ...] = ()
    trash: tuple[owned.TrashEntry, ...] = ()
    store_error: str | None = None
    timed_out: bool = False
    skipped_disabled: bool = False

    @property
    def removed(self) -> tuple[Entry, ...]:
        return tuple(e for e in self.entries if e.fate == REMOVED)

    @property
    def kept(self) -> tuple[Entry, ...]:
        return tuple(e for e in self.entries if e.fate == KEPT)

    @property
    def left(self) -> tuple[Entry, ...]:
        return tuple(e for e in self.entries if e.fate == LEFT)

    @property
    def removable(self) -> tuple[Entry, ...]:
        return tuple(e for e in self.entries if e.fate == REMOVABLE)

    @property
    def overdue(self) -> tuple[Entry, ...]:
        return tuple(e for e in self.entries if e.fate == REMOVABLE and e.waited_over_day)

    @property
    def owner_gone_entries(self) -> tuple[Entry, ...]:
        return tuple(e for e in self.entries if e.owner_gone)

    @property
    def unfinished_trash(self) -> tuple[owned.TrashEntry, ...]:
        return tuple(t for t in self.trash if t.fate == owned.WOULD_DELETE)

    def run_line(self) -> str:
        """One-line summary for timer logs and `scratch remove`."""
        if self.skipped_disabled:
            return "scratch sweep did nothing: scratch.enabled is off"
        if self.store_error and self.entries:
            return (f"scratch sweep kept {len(self.entries)} "
                    f"folder{'' if len(self.entries) == 1 else 's'}: {self.store_error}")
        trash_deleted = sum(1 for t in self.trash if t.fate == owned.DELETED)
        trash_left = sum(1 for t in self.trash if t.fate == owned.LEFT)
        parts = [f"removed {len(self.removed)}", f"kept {len(self.kept)}"]
        if trash_deleted:
            parts.append(f"trash deleted {trash_deleted}")
        if self.timed_out:
            left_count = len(self.left)
            parts.append(f"{left_count} removable left (time limit {TIME_LIMIT_S:g}s)")
        elif trash_left:
            parts.append(f"trash left {trash_left}")
        return "scratch sweep: " + ", ".join(parts)

    def lines(self) -> list[str]:
        out = [one.line() for one in self.entries]
        out += [one.line() for one in self.trash]
        if self.removing or self.skipped_disabled:
            out.append(self.run_line())
        elif not out:
            out.append("no scratch folders or unfinished trash entries")
        return out

    def as_json(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "removing": self.removing,
            "root": str(self.root_dir),
            "entries": [one.as_json() for one in self.entries],
            "trash": [one.as_json() for one in self.trash],
            "store_error": self.store_error,
            "timed_out": self.timed_out,
            "skipped_disabled": self.skipped_disabled,
            "summary": {
                "removed": len(self.removed),
                "kept": len(self.kept),
                "left": len(self.left),
                "removable": len(self.removable),
                "owner_gone": len(self.owner_gone_entries),
            },
        }


# -- sweep operations --------------------------------------------------------------------


def inspect(*, env: Mapping[str, str] | None = None, now: float | None = None,
            current: Settings | None = None,
            expected_host: str | None = None) -> Swept:
    """Read-only inspection of the scratch root and trash (`scratch list`, `doctor`).
    Takes no lock, writes nothing and creates no store."""
    cfg = read_settings(env) if current is None else current
    return _run_sweep(cfg, env=env, now=now, removing=False, include_owner_gone=False,
                      expected_host=expected_host)


def sweep(*, env: Mapping[str, str] | None = None, now: float | None = None,
          current: Settings | None = None, include_owner_gone: bool = False,
          respect_enabled: bool = False, expected_host: str | None = None) -> Swept:
    """Run one sweep under `scratch.lock`. Raises `ScratchBusy` when another sweep holds
    the lock. With `respect_enabled=True` (the timer), does nothing when `scratch.enabled`
    is false."""
    cfg = read_settings(env) if current is None else current
    if respect_enabled and not cfg.enabled:
        return Swept(enabled=False, removing=False, root_dir=scratch_root(env),
                     skipped_disabled=True)
    where = lock_path(env)
    where.parent.mkdir(parents=True, exist_ok=True)
    try:
        with files.lock(where, timeout_s=0):
            return _run_sweep(cfg, env=env, now=now, removing=True,
                              include_owner_gone=include_owner_gone,
                              expected_host=expected_host)
    except files.LockTimeout as exc:
        raise ScratchBusy(exc.holder) from None


def _list_root(root_dir: Path) -> tuple[Path | None, int | None, list[str], str | None]:
    """Resolve `root_dir` once and return `(real_root, root_dev, sorted_names, error)`."""
    if not os.path.lexists(root_dir):
        return None, None, [], None
    real_root = Path(os.path.realpath(root_dir))
    try:
        root_stat = os.stat(real_root)
    except FileNotFoundError:
        return None, None, [], None
    except OSError as exc:
        return real_root, None, [], f"scratch root can't be read: {exc.strerror or exc}"
    if not stat.S_ISDIR(root_stat.st_mode):
        return real_root, None, [], f"scratch root {real_root} is not a directory"
    try:
        names = sorted(os.listdir(real_root))
    except OSError as exc:
        return real_root, root_stat.st_dev, [], (
            f"scratch root can't be listed: {exc.strerror or exc}")
    return real_root, root_stat.st_dev, names, None


def _run_sweep(cfg: Settings, *, env: Mapping[str, str] | None, now: float | None,
               removing: bool, include_owner_gone: bool,
               expected_host: str | None) -> Swept:
    began = _monotonic()
    moment = _now() if now is None else float(now)
    root_dir = scratch_root(env)
    tlog = trash_log(env)
    trash, timed_out = tlog.retry(
        removing=removing,
        out_of_time=lambda: (_monotonic() - began) > TIME_LIMIT_S,
        limit_s=TIME_LIMIT_S,
    )
    real_root, root_dev, names, root_err = _list_root(root_dir)
    if root_err is not None:
        return Swept(enabled=cfg.enabled, removing=removing, root_dir=root_dir,
                     trash=tuple(trash), store_error=root_err, timed_out=timed_out)
    if not names or real_root is None or root_dev is None:
        return Swept(enabled=cfg.enabled, removing=removing, root_dir=root_dir,
                     trash=tuple(trash), timed_out=timed_out)

    entries: list[Entry] = []
    processes = owned.Processes()
    with _open_stores(env) as (conn, store_error):
        for name in names:
            place = real_root / name
            raw_place = root_dir / name
            if store_error is not None or conn is None:
                entries.append(Entry(
                    name=name, path=place, fate=KEPT, owner_state=STATE_UNKNOWN,
                    kept=Kept(place, D0, store_error or "the launcher store can't be read")))
                continue
            judged = _judge_entry(
                conn, place, raw_place, real_root, root_dev, cfg, processes,
                now=moment, include_owner_gone=include_owner_gone,
                expected_host=expected_host)
            if judged.fate != REMOVABLE or not removing:
                entries.append(judged)
            elif (_monotonic() - began) > TIME_LIMIT_S:
                timed_out = True
                entries.append(Entry(
                    name=judged.name, path=judged.path, fate=LEFT,
                    owner_state=judged.owner_state, marker=judged.marker,
                    agent=judged.agent, ended_at=judged.ended_at,
                    removable_at=judged.removable_at, owner_gone=judged.owner_gone,
                    waited_over_day=judged.waited_over_day))
            else:
                entries.append(_remove_entry(
                    judged, raw_place, real_root, root_dev, cfg, tlog, env=env,
                    now=moment, include_owner_gone=include_owner_gone,
                    expected_host=expected_host))
    return Swept(enabled=cfg.enabled, removing=removing, root_dir=root_dir,
                 entries=tuple(entries), trash=tuple(trash),
                 store_error=store_error, timed_out=timed_out)


def _judge_entry(conn: sqlite3.Connection, place: Path, raw_place: Path,
                 real_root: Path, root_dev: int, cfg: Settings,
                 processes: owned.Processes, *, now: float,
                 include_owner_gone: bool, expected_host: str | None) -> Entry:
    """Run D1 through D6 in order for one entry directly under `real_root`."""
    d1 = _check_place(place, real_root, root_dev)
    if d1 is not None:
        return Entry(name=place.name, path=place, fate=KEPT,
                     owner_state=STATE_NOT_OURS, kept=d1, not_ours=True)

    parsed = read_marker(place, expected_host=expected_host)
    if isinstance(parsed, Kept):
        return Entry(name=place.name, path=place, fate=KEPT,
                     owner_state=STATE_NOT_OURS, kept=parsed, not_ours=True)
    marker = parsed

    owner = _check_owner(conn, place, marker, now=now)
    if owner.kept is not None:
        if not (include_owner_gone and owner.owner_gone):
            return Entry(name=place.name, path=place, fate=KEPT,
                         owner_state=owner.state, marker=marker, agent=owner.agent,
                         kept=owner.kept, owner_gone=owner.owner_gone)

    keep_until: float | None = None
    removable_at: str | None = None
    if not owner.owner_gone:
        keep_days = cfg.done_keep_days if owner.is_done_job else cfg.keep_days
        keep_until, d4 = _check_keep(place, owner.ended_at_s, keep_days, now=now)
        if d4 is not None:
            rem_s, _ = _removable_timing(place, marker, keep_until, cfg.quiet_hours,
                                         now=now, quiet_passed=False)
            return Entry(name=place.name, path=place, fate=KEPT,
                         owner_state=owner.state, marker=marker, agent=owner.agent,
                         ended_at=owner.ended_at,
                         removable_at=_iso(rem_s) if rem_s is not None else None,
                         kept=d4)

    d5 = _check_quiet(place, marker, cfg.quiet_hours, now=now)
    if d5 is not None:
        rem_s, _ = _removable_timing(place, marker, keep_until, cfg.quiet_hours,
                                     now=now, quiet_passed=False)
        return Entry(name=place.name, path=place, fate=KEPT,
                     owner_state=owner.state, marker=marker, agent=owner.agent,
                     ended_at=owner.ended_at,
                     removable_at=_iso(rem_s) if rem_s is not None else None,
                     kept=d5, owner_gone=owner.owner_gone)

    rem_s, waited_over_day = _removable_timing(place, marker, keep_until, cfg.quiet_hours,
                                               now=now, quiet_passed=True)
    removable_at = _iso(rem_s) if rem_s is not None else None

    d6 = _check_in_use(place, raw_place, processes)
    if d6 is not None:
        return Entry(name=place.name, path=place, fate=KEPT,
                     owner_state=owner.state, marker=marker, agent=owner.agent,
                     ended_at=owner.ended_at, removable_at=removable_at,
                     kept=d6, owner_gone=owner.owner_gone)

    return Entry(name=place.name, path=place, fate=REMOVABLE,
                 owner_state=owner.state, marker=marker, agent=owner.agent,
                 ended_at=owner.ended_at, removable_at=removable_at,
                 owner_gone=owner.owner_gone, waited_over_day=waited_over_day)


def _remove_entry(judged: Entry, raw_place: Path, real_root: Path, root_dev: int,
                  cfg: Settings, tlog: owned.TrashLog, *,
                  env: Mapping[str, str] | None, now: float,
                  include_owner_gone: bool, expected_host: str | None) -> Entry:
    """Re-read D0, D5 and D6, then D1 and D2 just before renaming to trash and deleting."""
    assert judged.marker is not None
    place = judged.path
    marker = judged.marker

    # Re-read D0 (and confirm the owner record still allows removal).
    with _open_stores(env) as (conn, store_error):
        if store_error is not None or conn is None:
            return Entry(name=judged.name, path=place, fate=KEPT,
                         owner_state=STATE_UNKNOWN, marker=marker, agent=judged.agent,
                         ended_at=judged.ended_at, removable_at=judged.removable_at,
                         kept=Kept(place, D0, store_error or "the launcher store can't be read"),
                         owner_gone=judged.owner_gone)
        owner = _check_owner(conn, place, marker, now=now)
        if owner.kept is not None and not (include_owner_gone and owner.owner_gone):
            return Entry(name=judged.name, path=place, fate=KEPT,
                         owner_state=owner.state, marker=marker, agent=owner.agent,
                         kept=owner.kept, owner_gone=owner.owner_gone)
        if not owner.owner_gone:
            keep_days = cfg.done_keep_days if owner.is_done_job else cfg.keep_days
            _, d4 = _check_keep(place, owner.ended_at_s, keep_days, now=now)
            if d4 is not None:
                return Entry(name=judged.name, path=place, fate=KEPT,
                             owner_state=owner.state, marker=marker, agent=owner.agent,
                             ended_at=owner.ended_at, removable_at=judged.removable_at,
                             kept=d4)

    # Re-read D5 and D6 with a fresh process table.
    d5 = _check_quiet(place, marker, cfg.quiet_hours, now=now)
    if d5 is not None:
        return Entry(name=judged.name, path=place, fate=KEPT,
                     owner_state=judged.owner_state, marker=marker, agent=judged.agent,
                     ended_at=judged.ended_at, removable_at=judged.removable_at,
                     kept=d5, owner_gone=judged.owner_gone)

    d6 = _check_in_use(place, raw_place, owned.Processes())
    if d6 is not None:
        return Entry(name=judged.name, path=place, fate=KEPT,
                     owner_state=judged.owner_state, marker=marker, agent=judged.agent,
                     ended_at=judged.ended_at, removable_at=judged.removable_at,
                     kept=d6, owner_gone=judged.owner_gone)

    # Re-read D1 and D2 last before the rename call.
    d1 = _check_place(place, real_root, root_dev)
    if d1 is not None:
        return Entry(name=judged.name, path=place, fate=KEPT,
                     owner_state=STATE_NOT_OURS, kept=d1, not_ours=True)

    again_marker = read_marker(place, expected_host=expected_host)
    if isinstance(again_marker, Kept):
        return Entry(name=judged.name, path=place, fate=KEPT,
                     owner_state=STATE_NOT_OURS, kept=again_marker, not_ours=True)
    if again_marker != marker:
        return Entry(name=judged.name, path=place, fate=KEPT,
                     owner_state=STATE_NOT_OURS,
                     kept=Kept(place, D2, "marker changed before removal"),
                     not_ours=True)

    fields = marker.owner_fields(owner_gone=judged.owner_gone)
    moved = owned.move_to_trash(place, tlog.trash_dir, place.name,
                                **tlog.callbacks(place, fields))
    if isinstance(moved, owned.NotMoved):
        return Entry(name=judged.name, path=place, fate=KEPT,
                     owner_state=judged.owner_state, marker=marker, agent=judged.agent,
                     ended_at=judged.ended_at, removable_at=judged.removable_at,
                     kept=Kept(place, REMOVAL, f"could not be moved to trash: {moved.why}"),
                     owner_gone=judged.owner_gone)

    return Entry(name=judged.name, path=place, fate=REMOVED,
                 owner_state=judged.owner_state, marker=marker, agent=judged.agent,
                 ended_at=judged.ended_at, removable_at=judged.removable_at,
                 owner_gone=judged.owner_gone)


# -- timer entry point -------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    """`moxi-launcher-scratch`: one timer run of the scratch sweep."""
    from moxi.config import ConfigError

    parser = argparse.ArgumentParser(
        prog=COMMAND,
        description="Remove ended launches' and queue jobs' scratch folders once their "
                    "keep and quiet time pass. Does nothing while scratch.enabled is off.")
    parser.parse_args(argv)
    try:
        found = sweep(respect_enabled=True)
    except ScratchBusy as exc:
        print(f"{COMMAND}: {exc}", flush=True)
        return exc.exit_code
    except (ConfigError, OSError) as exc:
        print(f"{COMMAND}: launcher config can't be read ({exc}); nothing removed",
              file=sys.stderr, flush=True)
        return codes.ERROR
    print(found.run_line(), flush=True)
    return codes.OK


__all__ = [
    # keep-sorted start
    "COMMAND",
    "D0",
    "D1",
    "D2",
    "D3",
    "D4",
    "D5",
    "D6",
    "DONE_KEEP_DAYS",
    "DONE_KEEP_DAYS_DEFAULT",
    "EVERY",
    "Entry",
    "KEEP_DAYS",
    "KEEP_DAYS_DEFAULT",
    "KEPT",
    "KINDS",
    "KIND_JOB",
    "KIND_LAUNCH",
    "Kept",
    "LEFT",
    "LOCK_FILE",
    "LOG_FILE",
    "LOG_MAX_BYTES",
    "MARKER_NAME",
    "MODULE",
    "Marker",
    "OVERDUE_S",
    "QUIET_HOURS",
    "QUIET_HOURS_DEFAULT",
    "REMOVABLE",
    "REMOVAL",
    "REMOVED",
    "SCRATCH_DIR",
    "STATE_ENDED",
    "STATE_NOT_OURS",
    "STATE_OWNER_GONE",
    "STATE_RUNNING",
    "STATE_UNKNOWN",
    "ScratchBusy",
    "Settings",
    "Swept",
    "TIMER",
    "TIME_LIMIT_S",
    "TRASH_DIR",
    "declared",
    "host",
    "inspect",
    "job_dir_name",
    "launch_dir_name",
    "lock_path",
    "log_file",
    "main",
    "mount_points",
    "read_marker",
    "read_settings",
    "scratch_root",
    "settings_of",
    "sweep",
    "trash_dir",
    "trash_log",
    # keep-sorted end
]
