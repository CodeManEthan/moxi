"""The registry, `slots.json` in the state directory, and the module lock.

The registry holds, per slot, what a multiplexer can't rediscover on its own: `created`,
`name`, `hold` and `last` (`at`, `label`, `meta`, the run's token `run`, the `server` it
was placed under, `status_trusted`, the optional pane `scope`, and `ended`, how the run
ended or why it was settled),
plus an optional backend record (`backend`) where the backend cannot rediscover Moxi's
marks (WezTerm on native Windows), and backend job records (`jobs`) of the same kind.

    {"version": 2,
     "slots": {"3": {"created": 1793392266.1, "name": "review",
                     "hold": {"holder": "run-7", "until": 1793395866.0},
                     "last": {"at": 1793392300.5, "label": "agent", "meta": {...},
                              "run": "9f2c...", "server": "<boot id>:<tmux pid>",
                              "status_trusted": true,
                              "ended": {"at": 1793399000.0, "status": 0,
                                        "signal": null}}}}}

A `last` written by an older slots has no `run`, `server`, `status_trusted` or `ended`;
it reads with None, None, true and None.

The file is written as version 3 only while some row carries a `backend` record or `jobs`
is non-empty; otherwise it stays version 2, so Linux and macOS files remain readable by
older slots and launcher processes. Readers accept versions 1, 2 and 3. A version 1 file
upgrades to version 2 at the first write.

Every change runs under the one module lock, `locked()`: read the registry, read the
multiplexer, act, write with `write()`, which replaces the file in one step. The lock is
held for the critical section only, never across a wait. Reads take no lock: the atomic
replace always hands them a whole file. On Windows a read the replace refuses for a moment
is tried again (`moxi.files.windows_retry`).

A write drops holds that have run out, which read as absent anyway, and keeps every hold
with a null `until`.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import places
from .errors import RegistryError, TryAgain
from .model import HIGHEST, LOWEST, Hold, Last, PaneScope, RunEnd

VERSION = 2
#: The version written when any slot row or job carries a backend record.
VERSION_BACKEND = 3
#: The versions `parse` reads.
READS = (1, 2, 3)
#: Seconds a change waits for the module lock before `TryAgain`.
LOCK_WAIT = 10.0


@dataclass(frozen=True)
class ProcRef:
    """A stored process identity (`pid` and `started`, matching `moxi.proc.ProcId`)."""

    pid: int
    started: float


@dataclass
class BackendRow:
    """Backend hints for one slot row, tied to `server` (the mux server identity)."""

    kind: str
    server: str
    window_id: str | None = None
    home_tab_id: str | None = None
    home_pane_id: str | None = None
    run_tab_id: str | None = None
    run_pane_id: str | None = None
    worker_endpoint: str | None = None
    worker_token: str | None = None
    worker_proc: ProcRef | None = None
    child_proc: ProcRef | None = None
    exec_outcome: str | None = None
    exec_line: str | None = None


@dataclass
class JobRecord:
    """Backend record for one detached job, keyed by job name. `placed_at` is when its
    worker tab was made (None in a record written by an older slots)."""

    kind: str
    server: str
    window_id: str | None = None
    tab_id: str | None = None
    pane_id: str | None = None
    worker_endpoint: str | None = None
    worker_token: str | None = None
    worker_proc: ProcRef | None = None
    child_proc: ProcRef | None = None
    placed_at: float | None = None


@dataclass
class Row:
    """One slot's row: portable metadata plus an optional backend hint record."""

    created: float
    name: str | None = None
    hold: Hold | None = None
    last: Last | None = None
    backend: BackendRow | None = None

    def live_hold(self, now: float | None = None) -> Hold | None:
        now = time.time() if now is None else now
        return self.hold if self.hold is not None and self.hold.live(now) else None


@dataclass
class Registry:
    """The rows by slot number, plus backend job records where used."""

    rows: dict[int, Row] = field(default_factory=dict)
    jobs: dict[str, JobRecord] = field(default_factory=dict)

    def by_name(self, name: str) -> int | None:
        return next((n for n, row in self.rows.items() if row.name == name), None)


@contextmanager
def locked(timeout: float = LOCK_WAIT, path: Path | None = None) -> Iterator[None]:
    """Hold the module lock (or the lock file at `path`); `TryAgain` when it is not had in
    `timeout` seconds. Before it takes the module lock it reads the journal for the
    earlier boots a crashed reading of the registry would ask about
    (`runs.read_journal_first`), and while it holds either lock no journal is read
    (`runs.journal_closed`)."""
    from moxi import files

    from . import runs

    if path is None:
        try:
            runs.read_journal_first(read())
        except RegistryError:
            pass
    try:
        with files.lock(places.module_lock() if path is None else path,
                        timeout_s=timeout), runs.journal_closed():
            yield
    except files.LockTimeout as exc:
        raise TryAgain(f"the slots lock was not had in {timeout:g} s ({exc}); try "
                       "again") from None


def read(path: Path | None = None) -> Registry:
    """The registry; empty when the file does not exist. Raises `RegistryError` when it
    cannot be read or is not a registry this code knows. On Windows a read refused with
    `PermissionError`, as one is while another process replaces the file, is tried again
    for as long as `moxi.files.replace` tries, and raises only then."""
    from moxi import files

    path = places.registry() if path is None else path
    try:
        text = files.windows_retry(lambda: path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Registry()
    except OSError as exc:
        raise RegistryError(f"the registry {path} cannot be read: {exc}") from None
    try:
        return parse(json.loads(text))
    except (ValueError, TypeError, KeyError) as exc:
        raise RegistryError(f"the registry {path} is not one slots can read: {exc}; "
                            "move it aside and recreate the slots with `moxi slots "
                            "create`") from None


def parse(data: object) -> Registry:
    """A registry from its JSON value. Raises `ValueError` on anything else."""
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    version = data.get("version")
    if isinstance(version, bool) or version not in READS:
        raise ValueError(f"version {version!r}, and this code reads versions "
                         f"{', '.join(map(str, READS))}")
    slots = data.get("slots")
    if not isinstance(slots, dict):
        raise ValueError("no slots object")
    rows = {}
    for key, value in slots.items():
        if not (isinstance(key, str) and key.isdigit()
                and LOWEST <= int(key) <= HIGHEST):
            raise ValueError(f"slot key {key!r} is not a number from {LOWEST} to "
                             f"{HIGHEST}")
        rows[int(key)] = _row(key, value, version=version)
    jobs: dict[str, JobRecord] = {}
    raw_jobs = data.get("jobs")
    if raw_jobs is not None:
        if version < VERSION_BACKEND:
            raise ValueError("jobs records require registry version 3")
        if not isinstance(raw_jobs, dict):
            raise ValueError("jobs is not an object")
        for name, value in raw_jobs.items():
            if not isinstance(name, str) or not name:
                raise ValueError(f"job key {name!r} is not a non-empty string")
            jobs[name] = _job(name, value)
    return Registry(rows, jobs)


def _str_or_none(value: object) -> bool:
    return value is None or isinstance(value, str)


def _proc_ref(where: str, value: object) -> ProcRef | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError(f"{where} is not a process identity object")
    pid = value.get("pid")
    started = value.get("started")
    if (isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0
            or isinstance(started, bool) or not isinstance(started, (int, float))):
        raise ValueError(f"{where} has an invalid pid or start time")
    return ProcRef(pid, float(started))


def _backend_row(key: str, value: object) -> BackendRow | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError(f"slot {key}'s backend record is not an object")
    kind = value.get("kind")
    server = value.get("server")
    if not isinstance(kind, str) or not kind or not isinstance(server, str) or not server:
        raise ValueError(f"slot {key}'s backend record needs kind and server")
    str_fields = ("window_id", "home_tab_id", "home_pane_id", "run_tab_id", "run_pane_id",
                  "worker_endpoint", "worker_token", "exec_outcome", "exec_line")
    for field_name in str_fields:
        if not _str_or_none(value.get(field_name)):
            raise ValueError(f"slot {key}'s backend.{field_name} is not a string")
    return BackendRow(
        kind=kind,
        server=server,
        window_id=value.get("window_id"),
        home_tab_id=value.get("home_tab_id"),
        home_pane_id=value.get("home_pane_id"),
        run_tab_id=value.get("run_tab_id"),
        run_pane_id=value.get("run_pane_id"),
        worker_endpoint=value.get("worker_endpoint"),
        worker_token=value.get("worker_token"),
        worker_proc=_proc_ref(f"slot {key}'s backend.worker_proc",
                              value.get("worker_proc")),
        child_proc=_proc_ref(f"slot {key}'s backend.child_proc",
                             value.get("child_proc")),
        exec_outcome=value.get("exec_outcome"),
        exec_line=value.get("exec_line"),
    )


def _job(name: str, value: object) -> JobRecord:
    if not isinstance(value, dict):
        raise ValueError(f"job {name!r} is not an object")
    kind = value.get("kind")
    server = value.get("server")
    if not isinstance(kind, str) or not kind or not isinstance(server, str) or not server:
        raise ValueError(f"job {name!r} needs kind and server")
    for field_name in ("window_id", "tab_id", "pane_id", "worker_endpoint", "worker_token"):
        if not _str_or_none(value.get(field_name)):
            raise ValueError(f"job {name!r}'s {field_name} is not a string")
    placed_at = value.get("placed_at")
    if placed_at is not None and (isinstance(placed_at, bool)
                                  or not isinstance(placed_at, (int, float))):
        raise ValueError(f"job {name!r}'s placed_at is not a time")
    return JobRecord(
        kind=kind,
        server=server,
        window_id=value.get("window_id"),
        tab_id=value.get("tab_id"),
        pane_id=value.get("pane_id"),
        worker_endpoint=value.get("worker_endpoint"),
        worker_token=value.get("worker_token"),
        worker_proc=_proc_ref(f"job {name!r}'s worker_proc", value.get("worker_proc")),
        child_proc=_proc_ref(f"job {name!r}'s child_proc", value.get("child_proc")),
        placed_at=None if placed_at is None else float(placed_at),
    )


def _row(key: str, value: object, *, version: int) -> Row:
    if not isinstance(value, dict):
        raise ValueError(f"slot {key} is not an object")
    created = value.get("created")
    if not isinstance(created, (int, float)) or isinstance(created, bool):
        raise ValueError(f"slot {key} has no created time")
    name = value.get("name")
    if name is not None and not isinstance(name, str):
        raise ValueError(f"slot {key}'s name is not a string")
    hold = value.get("hold")
    if hold is not None:
        until = hold.get("until", False) if isinstance(hold, dict) else False
        if not (isinstance(hold, dict) and isinstance(hold.get("holder"), str)
                and (until is None or (isinstance(until, (int, float))
                                       and not isinstance(until, bool)))):
            raise ValueError(f"slot {key}'s hold has no holder or until")
        hold = Hold(hold["holder"], None if until is None else float(until))
    last = value.get("last")
    if last is not None:
        if not (isinstance(last, dict) and isinstance(last.get("at"), (int, float))
                and isinstance(last.get("label"), str)):
            raise ValueError(f"slot {key}'s last launch has no time or label")
        meta = last.get("meta")
        if meta is not None and not isinstance(meta, dict):
            raise ValueError(f"slot {key}'s last meta is not an object")
        run, server = last.get("run"), last.get("server")
        trusted = last.get("status_trusted", True)
        if not all(v is None or isinstance(v, str) for v in (run, server)) \
                or not isinstance(trusted, bool):
            raise ValueError(f"slot {key}'s last run, server or status_trusted is not one "
                             "slots wrote")
        last = Last(float(last["at"]), last["label"], meta, run, server, trusted,
                    _ended(key, last.get("ended")), _scope(key, last.get("scope")))
    raw_backend = value.get("backend")
    if raw_backend is not None and version < VERSION_BACKEND:
        raise ValueError(f"slot {key}'s backend record requires registry version 3")
    backend = _backend_row(key, raw_backend)
    return Row(float(created), name, hold, last, backend)


def _int_or_none(value: object) -> bool:
    return value is None or (isinstance(value, int) and not isinstance(value, bool))


def _scope(key: str, value: object) -> PaneScope | None:
    if value is None:
        return None
    if not (isinstance(value, dict) and isinstance(value.get("unit"), str)
            and (value.get("cgroup") is None or isinstance(value.get("cgroup"), str))
            and _int_or_none(value.get("max_mib"))
            and type(value.get("swap_mib")) is int and type(value.get("pid")) is int):
        raise ValueError(f"slot {key}'s pane scope is not one slots wrote")
    return PaneScope(value["unit"], value.get("cgroup"), value["pid"],
                     value.get("max_mib"), value["swap_mib"])


def _ended(key: str, value: object) -> RunEnd | None:
    if value is None:
        return None
    if not (isinstance(value, dict) and isinstance(value.get("at"), (int, float))
            and not isinstance(value.get("at"), bool)
            and _int_or_none(value.get("status")) and _int_or_none(value.get("signal"))
            and (value.get("settled") is None or isinstance(value.get("settled"), str))):
        raise ValueError(f"slot {key}'s last run's end is not one slots wrote")
    return RunEnd(float(value["at"]), value.get("status"), value.get("signal"),
                  value.get("settled"))


def _ended_json(ended: RunEnd | None) -> dict | None:
    if ended is None:
        return None
    out = {"at": ended.at, "status": ended.status, "signal": ended.signal}
    if ended.settled is not None:
        out["settled"] = ended.settled
    return out


def _last_json(last: Last | None) -> dict | None:
    if last is None:
        return None
    out = {"at": last.at, "label": last.label, "meta": last.meta, "run": last.run,
           "server": last.server, "status_trusted": last.status_trusted,
           "ended": _ended_json(last.ended)}
    if last.scope is not None:
        out["scope"] = asdict(last.scope)
    return out


def _proc_ref_json(ref: ProcRef | None) -> dict | None:
    if ref is None:
        return None
    return {"pid": ref.pid, "started": ref.started}


def _backend_json(record: BackendRow) -> dict:
    return {
        "kind": record.kind,
        "server": record.server,
        "window_id": record.window_id,
        "home_tab_id": record.home_tab_id,
        "home_pane_id": record.home_pane_id,
        "run_tab_id": record.run_tab_id,
        "run_pane_id": record.run_pane_id,
        "worker_endpoint": record.worker_endpoint,
        "worker_token": record.worker_token,
        "worker_proc": _proc_ref_json(record.worker_proc),
        "child_proc": _proc_ref_json(record.child_proc),
        "exec_outcome": record.exec_outcome,
        "exec_line": record.exec_line,
    }


def _job_json(record: JobRecord) -> dict:
    return {
        "kind": record.kind,
        "server": record.server,
        "window_id": record.window_id,
        "tab_id": record.tab_id,
        "pane_id": record.pane_id,
        "worker_endpoint": record.worker_endpoint,
        "worker_token": record.worker_token,
        "worker_proc": _proc_ref_json(record.worker_proc),
        "child_proc": _proc_ref_json(record.child_proc),
        "placed_at": record.placed_at,
    }


def dump(registry: Registry, now: float | None = None) -> dict:
    """The JSON value of `registry`, holds that have run out left out.

    Writes version 3 only while some row carries a backend record or `jobs` is non-empty;
    otherwise writes version 2.
    """
    now = time.time() if now is None else now
    has_backend = (any(row.backend is not None for row in registry.rows.values())
                   or bool(registry.jobs))
    slots = {}
    for number in sorted(registry.rows):
        row = registry.rows[number]
        hold = row.live_hold(now)
        entry: dict[str, object] = {
            "created": row.created,
            "name": row.name,
            "hold": None if hold is None else {"holder": hold.holder, "until": hold.until},
            "last": _last_json(row.last)}
        if row.backend is not None:
            entry["backend"] = _backend_json(row.backend)
        slots[str(number)] = entry
    out: dict[str, object] = {
        "version": VERSION_BACKEND if has_backend else VERSION,
        "slots": slots,
    }
    if has_backend and registry.jobs:
        out["jobs"] = {name: _job_json(record) for name, record in sorted(registry.jobs.items())}
    return out


def write(registry: Registry, path: Path | None = None) -> None:
    """Replace the registry file in one step (0600). Call it under `locked()`."""
    from moxi import files

    path = places.registry() if path is None else path
    text = json.dumps(dump(registry), indent=1, sort_keys=True) + "\n"
    try:
        files.atomic_write(path, text)
    except OSError as exc:
        raise RegistryError(f"the registry {path} cannot be written: {exc}") from None


def expired_holds(registry: Registry, now: float | None = None) -> list[tuple[int, Hold]]:
    """The holds in the file that have run out."""
    now = time.time() if now is None else now
    return [(n, row.hold) for n, row in sorted(registry.rows.items())
            if row.hold is not None and not row.hold.live(now)]


__all__ = ["VERSION", "VERSION_BACKEND", "READS", "LOCK_WAIT", "ProcRef", "BackendRow",
           "JobRecord", "Row", "Registry", "locked", "read", "parse", "dump", "write",
           "expired_holds"]
