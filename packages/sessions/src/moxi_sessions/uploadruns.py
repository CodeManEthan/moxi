"""Upload runs: the page's uploads, each one set of files sent one at a time and read by a
child process of its own.

A run is opened (`open_run`): sessions records it `open` and makes
`<sessions state dir>/incoming/<run>/`. Each file is added (`add_file`) as
`incoming/<run>/<n>`, `n` being its position in the set from 1, and its name, checked as a
member's name is (`uploads.bad_name`) and never used as a path, goes into
`incoming/<run>/names.json`. The run is started (`start_run`): recorded `queued`, one
detached child, `moxi sessions upload --run RUN`, is started, and its pid and start time
are recorded. The child (`run_child`) records the run `running`, reads the set as one
upload (each file `n` a member named by `names.json`), records it `done` with its counts
per file, or `failed`, and removes the run's folder whatever the outcome.

A run's id is 32 hexadecimal characters, never a path. Its record entry is the upload
entry `moxi_sessions.uploads` keeps, with `run`, `state` and the times it was `opened`,
`queued` and `started`; it holds no name the page sent.

**The stale-run sweep** (`sweep`) removes a run's folder only when no child is reading
it, or will: a run `open` for more than `STALE_S` seconds (a set never started); a run
`queued` with no child recorded for more than `STALE_S` (its start never finished); a run
`queued` or `running` whose recorded child `moxi.proc.alive` says is gone; and a `done` or
`failed` run's folder still there. A run whose child is alive is never touched. Each run
it removes is recorded `failed`. It also removes a folder in `incoming` that the record
names as no run, and a file at the top of `incoming` (a body the page server received but
never moved), once either is older than `STALE_S` by its last change.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from moxi import files, proc

from . import uploads
from .uploads import UNFINISHED, UploadResult, bad_name, read_record, write_record

#: The folder under sessions' state dir that holds the runs' files.
INCOMING_DIR = "incoming"
#: The file in a run's folder that names each file by its position.
NAMES_NAME = "names.json"
#: How old an unstarted run, or a stray file or folder, is before the sweep removes it.
STALE_S = 3600

OPEN, QUEUED, RUNNING, DONE, FAILED = "open", "queued", "running", "done", "failed"
STATES = (OPEN, QUEUED, RUNNING, DONE, FAILED)

#: Why a run failed, as the record keeps it: fixed text with no name or path in it.
WHY_NEVER_STARTED = "the run was never started"
WHY_START_FAILED = "the run's child couldn't be started"
WHY_CHILD_GONE = "the run's child ended before it finished"
WHY_CHILD_FAILED = "the upload failed"
WHY_NAMES = "the run's names can't be read"

_RUN_RE = re.compile(r"^[0-9a-f]{32}$")


class RunError(ValueError):
    """A run refused: not one, not in the state the act needs, or a file it can't take.
    Its words name no file the page sent."""


def incoming_dir() -> Path:
    """`<sessions state dir>/incoming`, the upload route's folder."""
    return uploads.state_dir() / INCOMING_DIR


def is_run(run: Any) -> bool:
    """Whether `run` has a run id's shape: 32 lower-case hexadecimal characters."""
    return isinstance(run, str) and bool(_RUN_RE.match(run))


def _run_dir(run: str) -> Path:
    if not is_run(run):
        raise RunError("not a run id")
    return incoming_dir() / run


def _entry(record: Mapping[str, Any], run: str) -> dict[str, Any]:
    found = next((e for e in record["uploads"] if e.get("run") == run), None)
    if found is None:
        raise RunError(f"no run {run}")
    return found


def _change(run: str, fn: Callable[[dict[str, Any]], None]) -> None:
    """Change run `run`'s record entry with `fn`, under the record's lock."""
    write_record(lambda record: fn(_entry(record, run)))


def _need(entry: Mapping[str, Any], *states: str) -> None:
    if entry.get("state") not in states:
        raise RunError(f"run {entry.get('run')} is {entry.get('state')}, not "
                       + " or ".join(states))


# --- the page server's acts -------------------------------------------------------------------

def open_run() -> str:
    """Sweep, then open a run: record it `open` and make its folder. Returns its id."""
    sweep()
    run = secrets.token_hex(16)
    now = time.time()

    def add(record: dict[str, Any]) -> None:
        record["uploads"] = uploads.trimmed(
            [*record["uploads"], {"run": run, "state": OPEN, "opened": now}])

    write_record(add)
    files.private_dir(_run_dir(run))
    return run


def add_file(run: str, n: int, name: str, path: Path) -> None:
    """Move the received file at `path` into open run `run` as file `n`, and name it
    `name` in the run's `names.json`. Raises RunError for a run that isn't open, an `n`
    below 1, past `uploads.MAX_MEMBERS` or taken, or a refused name; the file at `path`
    is then left where it is."""
    run_dir = _run_dir(run)
    _need(_entry(read_record(), run), OPEN)
    if not isinstance(n, int) or not 1 <= n <= uploads.MAX_MEMBERS:
        raise RunError(f"a file's position is from 1 to {uploads.MAX_MEMBERS:,}")
    if bad_name(name):
        raise RunError(f"file {n}'s name is {uploads.WHY_NAME}")
    names_path = run_dir / NAMES_NAME

    def claim(old: bytes | None) -> bytes:
        names = _names(old)
        if str(n) in names:
            raise RunError(f"file {n} was sent already")
        names[str(n)] = name
        return json.dumps(names).encode("utf-8")

    files.update(names_path, claim)
    try:
        files.replace(path, run_dir / str(n))
    except OSError:
        def release(old: bytes | None) -> bytes:
            names = _names(old)
            names.pop(str(n), None)
            return json.dumps(names).encode("utf-8")

        files.update(names_path, release)
        raise


def _names(data: bytes | None) -> dict[str, str]:
    """`names.json` read: position (as text) to name. Raises ValueError when it isn't
    one."""
    if not data:
        return {}
    names = json.loads(data)
    if not isinstance(names, dict) or not all(
            isinstance(k, str) and k.isdigit() and isinstance(v, str)
            for k, v in names.items()):
        raise ValueError(WHY_NAMES)
    return names


def _child_argv(run: str) -> list[str]:
    from moxi import paths

    return [str(paths.script("moxi")), "sessions", "upload", "--run", run]


#: How a run's child is started; tests put a stand-in here.
_spawn = proc.spawn


def start_run(run: str) -> str:
    """Start open run `run`: record it `queued`, start its child detached, and record
    the child's pid and start time. Returns the run's state then. Raises RunError for a
    run that isn't open, and when the child can't be started (the run is then `failed`
    and its folder removed)."""
    run_dir = _run_dir(run)

    def queue(entry: dict[str, Any]) -> None:
        _need(entry, OPEN)
        entry.update(state=QUEUED, queued=time.time())

    _change(run, queue)
    try:
        pid = _spawn(_child_argv(run), detached=True)
    except (OSError, ValueError) as exc:
        _fail(run, WHY_START_FAILED)
        _remove_dir(run_dir)
        raise RunError(WHY_START_FAILED) from exc
    ident = proc.identity(pid) if isinstance(pid, int) else None
    record_proc = {"pid": ident.pid, "started": ident.started} if ident else None

    def child(entry: dict[str, Any]) -> None:
        # The child records itself when it begins; this is the same process.
        if not isinstance(entry.get("proc"), Mapping):
            entry["proc"] = record_proc

    _change(run, child)
    return str(_entry(read_record(), run).get("state"))


def _fail(run: str, why: str) -> None:
    def fail(entry: dict[str, Any]) -> None:
        entry.update(state=FAILED, why=why, at=time.time())

    _change(run, fail)


# --- the child --------------------------------------------------------------------------------

def run_child(run: str, say: Callable[[str], None] | None = None) -> UploadResult:
    """Read queued run `run` as one upload: record it `running`, upload its files, each
    named by `names.json`, record it `done` with its counts (or `failed`), and remove
    its folder whatever the outcome. Reads nothing outside `incoming/<run>/`. Raises
    RunError for an id that isn't a run's or a run that isn't queued, before anything is
    read or removed."""
    run_dir = _run_dir(run)

    own = proc.identity(os.getpid())

    def begin(entry: dict[str, Any]) -> None:
        _need(entry, QUEUED)
        entry.update(state=RUNNING, started=time.time())
        if own is not None:
            entry["proc"] = {"pid": own.pid, "started": own.started}

    _change(run, begin)
    try:
        try:
            names = _names((run_dir / NAMES_NAME).read_bytes())
        except FileNotFoundError:
            names = {}
        except (OSError, ValueError):
            _fail(run, WHY_NAMES)
            raise RunError(WHY_NAMES) from None
        positions = sorted(int(k) for k in names)
        result = uploads._upload([run_dir / str(n) for n in positions],
                                 names=[names[str(n)] for n in positions], say=say,
                                 run=run)
    except RunError:
        raise
    except BaseException:
        _fail(run, WHY_CHILD_FAILED)
        raise
    finally:
        _remove_dir(run_dir)
    return result


# --- what the page and the doctor read --------------------------------------------------------

def runs() -> list[dict[str, Any]]:
    """Every run the record keeps, oldest first: its id, state, times, counts and its
    files by position. Reads the record only."""
    out = []
    for entry in read_record()["uploads"]:
        if not is_run(entry.get("run")):
            continue
        out.append({"run": entry["run"], "state": entry.get("state"),
                    "opened": entry.get("opened"), "at": entry.get("at"),
                    "why": entry.get("why"), "counts": entry.get("counts"),
                    "files": entry.get("files") or []})
    return out


def _stale_why(entry: Mapping[str, Any], now: float) -> str | None:
    """Why the sweep removes this run, or None when it leaves it."""
    state = entry.get("state")
    if state == OPEN and now - _number(entry.get("opened")) > STALE_S:
        return WHY_NEVER_STARTED
    child = entry.get("proc")
    if state == QUEUED and not isinstance(child, Mapping):
        return WHY_START_FAILED if now - _number(entry.get("queued")) > STALE_S else None
    if state in (QUEUED, RUNNING) and isinstance(child, Mapping):
        pid, started = child.get("pid"), child.get("started")
        if not isinstance(pid, int) or not isinstance(started, (int, float)):
            return WHY_CHILD_GONE
        if not proc.alive(proc.ProcId(pid, float(started))):
            return WHY_CHILD_GONE
    if state == RUNNING and not isinstance(child, Mapping) \
            and now - _number(entry.get("started")) > STALE_S:
        # A child records itself as it begins, so a running run with none is a record
        # written otherwise; it is given the hour an unstarted run is.
        return WHY_CHILD_GONE
    return None


def _number(value: Any) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) \
        else 0.0


def stale_runs(now: float | None = None) -> list[str]:
    """The runs the next sweep fails and removes, by id. Changes nothing."""
    now = time.time() if now is None else now
    return [e["run"] for e in read_record()["uploads"]
            if is_run(e.get("run")) and e.get("state") in UNFINISHED
            and _stale_why(e, now) is not None]


def sweep(now: float | None = None) -> list[str]:
    """Fail and remove each stale run, and remove what else in `incoming` no run will
    read (see the module's words). Returns the ids of the runs it failed."""
    now = time.time() if now is None else now
    failed: list[str] = []
    finished: set[str] = set()
    unfinished: set[str] = set()

    def mark(record: dict[str, Any], *, change: bool) -> None:
        failed.clear()
        finished.clear()
        unfinished.clear()
        for entry in record["uploads"]:
            run = entry.get("run")
            if not is_run(run):
                continue
            if entry.get("state") in UNFINISHED:
                why = _stale_why(entry, now)
                if why is None:
                    unfinished.add(run)
                    continue
                if change:
                    entry.update(state=FAILED, why=why, at=now)
                failed.append(run)
            finished.add(run)

    top = incoming_dir()
    if not top.is_dir():
        return []
    mark(read_record(), change=False)
    if failed:
        write_record(lambda record: mark(record, change=True))
    try:
        listed = list(os.scandir(top))
    except OSError:
        return failed
    for item in listed:
        path = Path(item.path)
        try:
            if item.is_dir(follow_symlinks=False):
                if item.name in unfinished:
                    continue
                age_s = now - item.stat(follow_symlinks=False).st_mtime
                if item.name in finished or age_s > STALE_S:
                    _remove_dir(path)
            elif now - item.stat(follow_symlinks=False).st_mtime > STALE_S:
                path.unlink()
        except OSError:
            continue
    return failed


def _remove_dir(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


__all__ = ["DONE", "FAILED", "INCOMING_DIR", "NAMES_NAME", "OPEN", "QUEUED", "RUNNING",
           "RunError", "STALE_S", "STATES", "add_file", "incoming_dir", "is_run",
           "open_run", "run_child", "runs", "stale_runs", "start_run", "sweep"]
