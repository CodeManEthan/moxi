"""A snapshot seat: a launch that runs memory, sessions and notes on a memory snapshot.

The launcher asks memory two things about a seat. `snapshot_plan` reads: it checks the
snapshot and gives the variables the seat's session runs with, the run folder's path and
the seat's working folder, making nothing, so a preview or a check of a launch writes
nowhere. `make_snapshot_run` writes: it makes the run folder, copies the snapshot's state
template into it, writes the run's protected paths and takes the run's lock. The launcher
calls it once, where a launch starts its child.

**The variables** (`SnapshotPlan.env`), each naming a place the module already reads:

- memory's cache root, the snapshot's `cache/`, so search, prompt notes and the recall
  brief read the frozen index;
- memory's state, data and runtime roots, the run's `state/`, `data/` and `runtime/`: the
  session table and the earlier recalls' log as they stood at the moment, and a place
  for the run's own writes, which stay in the run;
- memory's, sessions' and notes' config roots, the snapshot's `config/`, the copies made
  at the cut (`moxi_memory.snapshot.CONFIG_KEYS`), so sessions reads past sessions only
  from the snapshot's cut list and notes takes the frozen notes root;
- Claude Code's auto memory off (`moxi_memory.setup.AUTO_MEMORY_ENV`);
- `SNAPSHOT_ENV`, the run folder's absolute path, which marks the process as in a seat.

**The run folder** is `runs/<launch id>/` in the snapshot's folder. It holds `state/`,
`data/`, `runtime/`, the protected paths (`PROTECTED`) and the run's lock (`RUN_LOCK`).
The snapshot itself is never written. A run whose snapshot froze the repo the working
folder lies in also gets its own clone of that repo under `work/`, made with
`--no-hardlinks`, so a write there stays in the run. Any number of runs, at once or
later, see the same snapshot.

**A nested launch.** Inside a seat memory's places point into the snapshot, so a launch
made from inside one finds its snapshot through the caller's run folder, which
`SNAPSHOT_ENV` names: `snapshot_plan` and `make_snapshot_run` take that folder in place of
a name. Inside a seat a name other than the seat's own snapshot, or a run folder of
another, is refused, so every child of a seat runs on the seat's snapshot. A nested run
copies the caller's protected paths, which were worked out in the launcher's live
environment.

**The protected paths** (`PROTECTED`, read with `load_protected`) are the live places on
disk an agent in the seat must not reach, each with its kind, worked out at a top-level
launch in the launcher's live environment:

- `notes`: each live notes folder the snapshot froze, and the launch's own live notes
  folder;
- `module`: the live data, state, cache and runtime folders of every installed Moxi
  module, the core's own folders left out; memory's data folder, which holds the
  snapshots, carries two exceptions, the snapshot's frozen `notes/` and this run's
  `work/`;
- `repo`: each live repo the snapshot holds a clone of;
- `worktree` and `git`: each linked worktree of such a repo, and its common git folder,
  where they lie outside the repo, as git lists them at launch;
- `transcripts`: each transcript root, account root and archive folder sessions reads in
  the live environment, and each folder the snapshot's cut list was listed under or
  reads an archive copy from;
- `history`: the harness history files (`HISTORY`), under each harness's own folder and
  under the folder of every account the core `accounts` setting lists for it.

A path lies in a protected entry when it is at or under the entry and at or under none of
its exceptions. Each entry and exception is kept as written and as its real path at
launch.

This module's locks go through `moxi.files`, so seats run on Linux, macOS and Windows.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
from collections.abc import Iterable, Mapping
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import settings, snapshot, snapshot_guard
from .snapshot import Refused
from .snapshot_guard import SNAPSHOT_ENV

#: A run folder's parts.
RUN_STATE_DIR = "state"
RUN_DATA_DIR = "data"
RUN_RUNTIME_DIR = "runtime"
#: The run's protected paths, written at launch.
PROTECTED = "protected.json"
#: The lock a run holds while it runs.
RUN_LOCK = "run.lock"
#: The protected paths file's format version.
PROTECTED_FORMAT = 1
#: The kinds of protected entry.
KIND_GIT = "git"
KIND_HISTORY = "history"
KIND_MODULE = "module"
KIND_NOTES = "notes"
KIND_REPO = "repo"
KIND_TRANSCRIPTS = "transcripts"
KIND_WORKTREE = "worktree"
KINDS = (KIND_GIT, KIND_HISTORY, KIND_MODULE, KIND_NOTES, KIND_REPO, KIND_TRANSCRIPTS,
         KIND_WORKTREE)
#: The harness history files, by harness, under the harness's own folder
#: (`moxi.harnesses.own_dir`) and each listed account's folder (`moxi.accounts.listed`):
#: the prompts typed in every session, and Claude Code's copies of the files its sessions
#: edited.
HISTORY = {"claude": ("file-history", "history.jsonl"), "codex": ("history.jsonl",)}
#: The modules whose config the seat reads from the snapshot's copies.
CONFIG_MODULES = ("memory", "notes", "sessions")
#: The notes interface a seat speaks: `notes_dir`.
NOTES_INTERFACE = 1

_LAUNCH_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")


@dataclass(frozen=True)
class SnapshotPlan:
    """What a seat on a snapshot runs with, as `snapshot_plan` read it.

    * `name`, `snapshot_id`, `snapshot_dir`, `at`: the snapshot, its folder and its moment.
    * `cut_list`: sessions' cut list in the snapshot, the transcripts as they stood then.
    * `launch_id`, `run_dir`: the launch and the run folder `make_snapshot_run` makes.
    * `work_dir`: the launch's working folder, as the launch named it.
    * `seat_dir`: the seat's working folder: the matching place in the run's clone of the
      repo `work_dir` lies in, or `work_dir` itself when it lies in the caller's run clone.
    * `env`: the variables the seat's session runs with, `SNAPSHOT_ENV` among them.
    * `notes`: each live notes folder the snapshot froze, to its frozen copy.
    * `caller_run_dir`: the caller's run folder, for a launch made from inside a seat.
    """

    name: str
    snapshot_id: str
    snapshot_dir: Path
    at: float
    launch_id: str
    run_dir: Path
    work_dir: Path
    seat_dir: Path
    env: Mapping[str, str]
    notes: Mapping[str, Path] = field(default_factory=dict)
    caller_run_dir: Path | None = None

    @property
    def cut_list(self) -> Path:
        return snapshot.cut_list_file(self.snapshot_dir)


@dataclass(frozen=True)
class ProtectedPath:
    """One protected entry: its kind, the path as written and its real path at launch,
    and its exceptions, each as `(written, real)`."""

    kind: str
    path: str
    real: str
    exceptions: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Protected:
    """A run's protected paths, as `load_protected` read them, and `work_dir`, the run
    clone's folder the seat may write in: the run's own `work/`, or the caller's for a
    launch from inside a seat that works in the caller's clone."""

    snapshot_dir: str
    run_dir: str
    entries: tuple[ProtectedPath, ...]
    work_dir: str = ""


class SnapshotRun:
    """A run `make_snapshot_run` made: its plan, its folder, its protected paths file, and
    the run's lock, held by this process until `release` or until it exits. Use it as a
    context manager to release the lock at the block's end."""

    def __init__(self, plan: SnapshotPlan, hold: ExitStack):
        self.plan = plan
        self.run_dir = plan.run_dir
        self.protected = plan.run_dir / PROTECTED
        self.lock_path = plan.run_dir / RUN_LOCK
        self._hold = hold

    @property
    def env(self) -> Mapping[str, str]:
        return self.plan.env

    def release(self) -> None:
        """Let the run's lock go. A second call does nothing."""
        self._hold.close()

    def __enter__(self) -> SnapshotRun:
        return self

    def __exit__(self, *exc) -> None:
        self.release()


# -- reading ----------------------------------------------------------------------------

def snapshot_plan(name: str | os.PathLike, *, launch_id: str, work_dir: str | os.PathLike,
                  env: Mapping[str, str] | None = None) -> SnapshotPlan:
    """The plan of a seat on the snapshot `name`, or, for a launch made from inside a
    seat, on the snapshot of the caller's run folder `name` (an absolute path), for the
    launch `launch_id` working in `work_dir`. Reads, and makes nothing. `env` is the
    launching process's environment (`os.environ` when None).

    Raises `Refused`, with the fix, when the snapshot isn't there, was cut by a memory
    newer than this one, lacks a part a seat reads, or holds a cut list that can't be
    read, when the sessions installed doesn't offer the interface the snapshot-read guard
    reads a call with, since the guard would refuse the seat's every call, when inside a
    seat `name` names another snapshot or a run folder of one, and when `work_dir` lies in
    no git repository (a limit of this version) or in a work tree the snapshot holds no
    clone of (`snapshot_repo.seat_dir`)."""
    env = os.environ if env is None else env
    _check_launch_id(launch_id)
    work = Path(work_dir)
    if not work.is_absolute():
        raise Refused(f"the working folder {work} is not an absolute path",
                      "give the launch's working folder as an absolute path")
    caller = _caller_run_dir(name, env)
    if caller is not None:
        snapshot_dir = caller.parent.parent
    else:
        snapshot_dir = _snapshot_dir(str(name), env)
    found = _read_manifest(snapshot_dir)
    _check_parts(snapshot_dir)
    _check_guard()
    run_dir = snapshot_dir / snapshot.RUNS_DIR / launch_id
    from . import snapshot_repo

    seat = snapshot_repo.seat_dir(snapshot_dir, run_dir, work, caller_run_dir=caller)
    return SnapshotPlan(
        name=found["name"], snapshot_id=snapshot_dir.name, snapshot_dir=snapshot_dir,
        at=float(found["at"]), launch_id=launch_id, run_dir=run_dir, work_dir=work,
        seat_dir=seat, env=_variables(snapshot_dir, run_dir),
        notes=_frozen_notes(snapshot_dir, found), caller_run_dir=caller)


def _check_launch_id(launch_id: str) -> None:
    if (not isinstance(launch_id, str) or not _LAUNCH_ID.fullmatch(launch_id)
            or launch_id.endswith(".")):
        raise Refused(f"{launch_id!r} can't name a run folder",
                      "give the launch's id: letters, digits, '.', '_' and '-'")


def _caller_run_dir(name: str | os.PathLike, env: Mapping[str, str]) -> Path | None:
    """The caller's run folder when `name` is one, or when the launching process runs in
    a seat; None for a launch from outside a seat that names a snapshot."""
    own = env.get(SNAPSHOT_ENV) or None
    given = os.fspath(name)
    if os.path.isabs(given):
        run_dir = Path(given)
        if own is not None and _real_snapshot_dir(given) != _real_snapshot_dir(own):
            raise Refused(f"this seat runs on its own memory snapshot, and {run_dir} is "
                          "not a run of it",
                          "launch from outside the seat to run on another snapshot")
    elif own is None:
        return None
    else:
        run_dir = Path(own)
        found = _read_manifest(run_dir.parent.parent, missing=False)
        if found.get("name") != given:
            raise Refused(f"this seat runs on its own memory snapshot, not {given}",
                          "launch from outside the seat to run on another snapshot")
    if (run_dir.parent.name != snapshot.RUNS_DIR
            or not (run_dir.parent.parent / snapshot.MANIFEST).is_file()):
        raise Refused(f"{run_dir} is not a memory snapshot seat's run folder",
                      f"name a snapshot, or the run folder {SNAPSHOT_ENV} names")
    return run_dir


def _real_snapshot_dir(run_dir: str) -> str:
    """The real path of the snapshot folder that holds the run folder `run_dir`."""
    return os.path.dirname(os.path.dirname(os.path.realpath(run_dir)))


def _snapshot_dir(name: str, env: Mapping[str, str]) -> Path:
    snapshot.check_name(name)
    snapshot_id = snapshot.names(env).get(name)
    if snapshot_id is None:
        raise Refused(f"there is no memory snapshot named {name}",
                      f"cut it with moxi memory snapshot add {name} --at TIME")
    return snapshot.snapshots_dir(env) / snapshot_id


def _read_manifest(snapshot_dir: Path, *, missing: bool = True) -> dict[str, Any]:
    import tomllib

    from . import index

    path = snapshot_dir / snapshot.MANIFEST
    try:
        with open(path, "rb") as fh:
            found = tomllib.load(fh)
    except (OSError, ValueError) as exc:
        if not missing:
            return {}
        raise Refused(f"the memory snapshot's manifest {path} can't be read ({exc})",
                      "cut the snapshot again") from None
    fmt, schema = found.get("format"), found.get("schema")
    if not isinstance(fmt, int) or fmt > snapshot.FORMAT:
        raise Refused(f"the memory snapshot in {snapshot_dir} was cut by a newer memory "
                      f"(format {fmt})", "upgrade moxi-memory, or cut the snapshot again")
    if not snapshot.schema_readable(schema):
        name = found.get("name")
        raise Refused(f"the memory snapshot {name} was cut under index schema {schema}, "
                      f"which this memory can't read (it reads 1 to {len(index.SCHEMA)}; "
                      f"moxi memory snapshot list marks it {snapshot.OLD_SCHEMA})",
                      f"cut it again: moxi memory snapshot add {name} --like {name} "
                      "--replace")
    if not isinstance(found.get("name"), str) or not isinstance(found.get("at"), int | float):
        raise Refused(f"the memory snapshot's manifest {path} names no snapshot or moment",
                      "cut the snapshot again")
    return found


def _check_parts(snapshot_dir: Path) -> None:
    """Refuse a snapshot that lacks a part a seat reads, or whose cut list can't be read:
    a seat on it would find no index, or a transcript guard that refuses every path."""
    from . import index
    from .state import STATE_DB

    needed = [snapshot_dir / snapshot.CACHE_DIR / settings.MODULE / index.INDEX_DIR
              / index.POINTER,
              snapshot_dir / snapshot.STATE_TEMPLATE_DIR / STATE_DB,
              *(snapshot_dir / snapshot.CONFIG_DIR / m / "config.toml"
                for m in CONFIG_MODULES)]
    for path in needed:
        if not path.is_file():
            raise Refused(f"the memory snapshot in {snapshot_dir} lacks {path.name} "
                          f"({path})", "cut the snapshot again")
    cut_list_roots(snapshot.cut_list_file(snapshot_dir))


def _check_guard() -> None:
    """Refuse a seat whose snapshot-read guard couldn't read a call: it would refuse every
    one."""
    try:
        snapshot_guard.sessions_api()
    except LookupError as exc:
        raise Refused(f"a seat on a snapshot runs under its snapshot-read guard, and {exc}",
                      "upgrade moxi-sessions") from None


def cut_list_roots(path: Path) -> tuple[str, ...]:
    """The folders the cut list at `path` reads from: each entry's root, and the archive
    folder of each entry that names an archive copy. Raises `Refused` when the list can't
    be read as one."""
    out: dict[str, None] = {}
    try:
        with open(path, encoding="utf-8") as fh:
            lines = [raw for raw in fh.read().split("\n") if raw.strip()]
        head = json.loads(lines[0]) if lines else None
        if not isinstance(head, dict) or not isinstance(head.get("cut_list"), int):
            raise ValueError("it doesn't open with a cut list's head")
        for raw in lines[1:]:
            entry = json.loads(raw)
            root, rel_path = entry["root"], entry["rel_path"]
            if not isinstance(root, str) or not isinstance(rel_path, str) or not root:
                raise ValueError("an entry names no root")
            out[root] = None
            archive = entry.get("archive")
            if isinstance(archive, str) and archive:
                out[_archive_dir(archive, rel_path)] = None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise Refused(f"the memory snapshot's cut list {path} can't be read ({exc}), so "
                      "a seat on it would be refused every path", "cut the snapshot again"
                      ) from None
    return tuple(out)


def _archive_dir(archive: str, rel_path: str) -> str:
    """The archive folder an entry's archive copy lies in: the copy's path less the
    entry's path under its root, else the copy's own folder."""
    parts = Path(archive).parts
    tail = tuple(p for p in rel_path.split("/") if p)
    if tail and len(parts) > len(tail) and parts[-len(tail):] == tail:
        return str(Path(*parts[:-len(tail)]))
    return os.path.dirname(archive)


def _variables(snapshot_dir: Path, run_dir: Path) -> dict[str, str]:
    from moxi import names

    from .setup import AUTO_MEMORY_ENV

    own = names.env_prefix(settings.MODULE)
    out = {
        f"{own}CACHE_HOME": str(snapshot_dir / snapshot.CACHE_DIR),
        f"{own}STATE_HOME": str(run_dir / RUN_STATE_DIR),
        f"{own}DATA_HOME": str(run_dir / RUN_DATA_DIR),
        f"{own}RUNTIME_DIR": str(run_dir / RUN_RUNTIME_DIR),
        AUTO_MEMORY_ENV: "1",
        SNAPSHOT_ENV: str(run_dir),
    }
    for module in CONFIG_MODULES:
        out[f"{names.env_prefix(module)}CONFIG_HOME"] = str(snapshot_dir / snapshot.CONFIG_DIR)
    return dict(sorted(out.items()))


def seat_variables() -> tuple[str, ...]:
    """The name of each variable a seat's session is launched with (`SnapshotPlan.env`)."""
    return tuple(_variables(Path(), Path()))


def _frozen_notes(snapshot_dir: Path, found: Mapping[str, Any]) -> dict[str, Path]:
    notes = found.get("notes")
    if not isinstance(notes, Mapping):
        return {}
    out = {}
    for held in notes.get("folders") or ():
        if isinstance(held, Mapping) and isinstance(held.get("live"), str) \
                and isinstance(held.get("copy"), str):
            out[held["live"]] = snapshot_dir / held["copy"]
    return out


# -- writing ----------------------------------------------------------------------------

def make_snapshot_run(name: str | os.PathLike, *, launch_id: str,
                      work_dir: str | os.PathLike, notes_dir: str | os.PathLike | None = None,
                      env: Mapping[str, str] | None = None,
                      sandboxed: bool = False) -> SnapshotRun:
    """Make the run folder of a seat on the snapshot `name` (or the caller's run folder,
    as `snapshot_plan` takes it) for the launch `launch_id` working in `work_dir`: the
    state template copied in, the run's `data/` and `runtime/`, the protected paths, the
    run's own clone of a repo the snapshot froze when the working folder lies in one, and
    the run's lock, held by this process (`SnapshotRun.release`). `notes_dir` is the
    launch's notes folder as the launch names it, if it names one. `env` is the
    launching process's environment (`os.environ` when None). With `sandboxed`, the run is
    one whose shell commands run in the OS sandbox: it also gets its canary, the harness
    settings folders in its clone and its sandbox record (`snapshot_sandbox.prepare`).

    Raises `Refused` as `snapshot_plan` does, when the run folder is already there or
    the protected paths can't be worked out, and with `sandboxed` on a system the sandbox
    doesn't run on (Windows) or on a snapshot of an older format, whose cut list's file
    name the sandbox would show; a run that fails leaves no folder."""
    from moxi import files

    env = os.environ if env is None else env
    if sandboxed:
        from . import snapshot_sandbox

        snapshot_sandbox.refuse_unsupported()
    plan = snapshot_plan(name, launch_id=launch_id, work_dir=work_dir, env=env)
    if sandboxed:
        _refuse_old_format(plan)
    run_dir = plan.run_dir
    try:
        run_dir.mkdir(mode=0o700)
    except FileExistsError:
        raise Refused(f"the run folder {run_dir} is already there",
                      "launch with a new launch id") from None
    hold = ExitStack()
    try:
        hold.enter_context(files.lock(run_dir / RUN_LOCK, timeout_s=0))
        _copy_state(plan.snapshot_dir / snapshot.STATE_TEMPLATE_DIR,
                    run_dir / RUN_STATE_DIR / settings.MODULE)
        for part in (RUN_DATA_DIR, RUN_RUNTIME_DIR):
            files.private_dir(run_dir / part)
        from . import snapshot_repo

        own_work = run_dir / snapshot_repo.WORK_DIR
        if plan.caller_run_dir is not None:
            caller = load_protected(plan.caller_run_dir)
            kept = None if _within(plan.seat_dir, own_work) else Path(caller.work_dir)
            entries = _moved(caller.entries, plan.caller_run_dir, run_dir, keep=kept)
            work = kept or own_work
        else:
            entries = protected_paths(plan, notes_dir=notes_dir, env=env)
            work = own_work
        protected = Protected(str(plan.snapshot_dir), str(run_dir), tuple(entries), str(work))
        write_protected(run_dir, protected)
        if _within(plan.seat_dir, own_work):
            snapshot_repo.clone_into_run(plan.snapshot_dir, run_dir, plan.work_dir)
            # A working folder made after the commit the clone holds, so the seat starts.
            plan.seat_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        if sandboxed:
            snapshot_sandbox.prepare(run_dir, protected, plan.seat_dir)
    except BaseException:
        hold.close()
        snapshot.remove_tree(run_dir)
        raise
    return SnapshotRun(plan, hold)


def _refuse_old_format(plan: SnapshotPlan) -> None:
    """Refuse a sandboxed run on a snapshot cut before `snapshot.FORMAT`: its cut list has
    the old file name, which the sandbox would show the seat's agent."""
    fmt = _read_manifest(plan.snapshot_dir).get("format")
    if fmt != snapshot.FORMAT:
        raise Refused(f"the memory snapshot {plan.name} was cut in format {fmt}, and a "
                      f"sandboxed seat needs format {snapshot.FORMAT}",
                      f"cut it again: moxi memory snapshot add {plan.name} --like "
                      f"{plan.name} --replace, or launch with the sandbox off")


def _copy_state(template_dir: Path, dest_dir: Path) -> None:
    """Copy the state template into `dest_dir`, every file the run's own to write."""
    from moxi import files

    files.private_dir(dest_dir)
    for here, dirs, names_ in os.walk(template_dir):
        rel = os.path.relpath(here, template_dir)
        target = dest_dir if rel == "." else dest_dir / rel
        for name in dirs:
            files.private_dir(target / name)
        for name in names_:
            shutil.copyfile(os.path.join(here, name), target / name)
            os.chmod(target / name, stat.S_IRUSR | stat.S_IWUSR)


def protected_paths(plan: SnapshotPlan, *, notes_dir: str | os.PathLike | None = None,
                    env: Mapping[str, str] | None = None) -> list[ProtectedPath]:
    """The live places an agent in the seat must not reach, each with its kind, worked
    out in the launching process's environment `env` (`os.environ` when None). Raises
    `Refused` when sessions' or a module's places can't be read."""
    env = os.environ if env is None else env
    out: dict[tuple[str, str], ProtectedPath] = {}

    def add(kind: str, path: str | os.PathLike, exceptions: Iterable[str] = ()) -> None:
        written = os.path.normpath(os.path.abspath(os.fspath(path)))
        key = (kind, written)
        if key not in out:
            out[key] = ProtectedPath(kind, written, _real(written),
                                     tuple((e, _real(e)) for e in exceptions))

    for live in plan.notes:
        add(KIND_NOTES, live)
    own_notes = _launch_notes_dir(plan.work_dir, notes_dir)
    if own_notes is not None:
        add(KIND_NOTES, own_notes)
    from . import snapshot_repo

    memory_data = os.path.normpath(os.path.abspath(settings.data_dir(env)))
    notes_copy = str(plan.snapshot_dir / snapshot.NOTES_DIR)
    work_copy = str(plan.run_dir / snapshot_repo.WORK_DIR)
    for module_dir in _module_dirs(env):
        exceptions = (notes_copy, work_copy) if module_dir == memory_data else ()
        add(KIND_MODULE, module_dir, exceptions)
    for kind, path in snapshot_repo.protected_places(plan.snapshot_dir):
        add(kind, path)
    roots, history = _harness_places(env)
    for root in (*roots, *cut_list_roots(plan.cut_list)):
        add(KIND_TRANSCRIPTS, root)
    for path in history:
        add(KIND_HISTORY, path)
    return list(out.values())


def _real(path: str) -> str:
    try:
        return os.path.realpath(path)
    except (OSError, ValueError):
        return path


def _launch_notes_dir(work_dir: Path, notes_dir) -> str | None:
    """The launch's own live notes folder: the one it names, else the one notes resolves
    for its working folder, as notes reads either; None without notes or when it
    resolves none."""
    from . import links

    link = links.load(links.NOTES, NOTES_INTERFACE)
    if not link.ready:
        return os.path.expanduser(os.fspath(notes_dir)) if notes_dir else None
    try:
        found = link.api.notes_dir(str(work_dir), override=notes_dir or None)
    except Exception as exc:  # noqa: BLE001 -- notes' refusal or config error, named in the refusal
        raise Refused(f"notes can't say the notes folder for {work_dir} ({exc})",
                      "name the launch's notes folder with --notes-dir") from None
    return None if found.dir is None else os.fspath(found.dir)


def _module_dirs(env: Mapping[str, str]) -> list[str]:
    """The live data, state, cache and runtime folders of every installed module but the
    core."""
    from moxi import modules, names
    from moxi.paths import Layout

    out: dict[str, None] = {}
    for entry in modules.installed():
        if entry.name == names.HARNESS or not names.is_module_name(entry.name):
            continue
        layout = Layout(entry.name)
        for place in (layout.data_dir, layout.state_dir, layout.cache_dir,
                      layout.runtime_dir):
            out[os.path.normpath(os.path.abspath(place(env)))] = None
    return list(out)


def _harness_places(env: Mapping[str, str]) -> tuple[list[str], list[str]]:
    """The transcript roots (`_transcript_roots`) and the history files
    (`_history_files`) of every harness in `env`, the core `accounts` setting read once
    for both. sessions reads a refused setting as the implicit accounts only, which would
    leave the listed accounts' folders unprotected, so a setting that can't be read
    raises `Refused`."""
    from moxi import accounts
    from moxi.config import ConfigError

    try:
        listed = accounts.listed(env=env)
    except ConfigError as exc:
        raise Refused(f"the core `accounts` setting can't be read ({exc}), so the seat's "
                      "protected paths can't be written",
                      "fix the core's `accounts` setting (moxi doctor moxi)") from None
    return _transcript_roots(env), _history_files(env, listed)


def _transcript_roots(env: Mapping[str, str]) -> list[str]:
    """Every root sessions reads a harness from in `env`: live roots, account roots,
    Cowork roots and archive folders. Read through `_harness_places`, which refuses an
    `accounts` setting that can't be read before sessions reads it."""
    from moxi import harnesses
    from moxi.config import ConfigError

    api = snapshot.sessions_api()
    out: list[str] = []
    for harness in sorted(harnesses.known(env)):
        try:
            found = api.roots(harness, env)
        except ValueError:
            continue
        except (ConfigError, LookupError) as exc:
            raise Refused(f"sessions can't name {harness}'s transcript roots ({exc}), so "
                          "the seat's protected paths can't be written",
                          "fix sessions' config, or the variable that places the home "
                          "folder") from None
        out.extend(str(item.path) for item in found)
    return out


def _history_files(env: Mapping[str, str], listed: Iterable[Any]) -> list[str]:
    """Each harness's history files (`HISTORY`) under its own folder in `env`, then
    under the folder of each account of it in `listed` (`moxi.accounts.Account`), each
    path once."""
    from moxi import harnesses

    listed = list(listed)
    out: dict[str, None] = {}
    for harness, found in sorted(HISTORY.items()):
        try:
            own = harnesses.own_dir(harness, env)
        except LookupError:
            own = None
        homes = [own, *(a.home_dir for a in listed if a.harness == harness)]
        for home in homes:
            if home is None:
                continue
            for name in found:
                out.setdefault(os.path.normpath(os.path.abspath(Path(home) / name)))
    return list(out)


def _moved(entries: Iterable[ProtectedPath], old: Path, new: Path, *,
           keep: Path | None = None) -> list[ProtectedPath]:
    """`entries` with each path under the run folder `old` moved under `new`, but for
    those at or under `keep`, the caller's clone a nested seat goes on working in."""
    def move(path: str) -> str:
        if keep is not None and _within(Path(path), keep):
            return path
        rel = os.path.relpath(path, old)
        return path if rel == os.pardir or rel.startswith(os.pardir + os.sep) \
            else os.path.normpath(os.path.join(new, rel))

    return [ProtectedPath(e.kind, move(e.path), move(e.real),
                          tuple((move(w), move(r)) for w, r in e.exceptions))
            for e in entries]


def _within(path: Path, top: Path) -> bool:
    """True when `path` is `top` or lies under it, as written."""
    rel = os.path.relpath(os.path.normpath(path), os.path.normpath(top))
    return rel != os.pardir and not rel.startswith(os.pardir + os.sep)


def _work_name() -> str:
    from .snapshot_repo import WORK_DIR

    return WORK_DIR


def write_protected(run_dir: Path, protected: Protected) -> None:
    """Write the run's protected paths file, read-only."""
    from moxi import files

    data = {"protected": PROTECTED_FORMAT, "snapshot": protected.snapshot_dir,
            "run": protected.run_dir, "work": protected.work_dir,
            "entries": [{"kind": e.kind, "path": e.path, "real": e.real,
                         "exceptions": [{"path": w, "real": r} for w, r in e.exceptions]}
                        for e in protected.entries]}
    path = run_dir / PROTECTED
    files.atomic_write(path, json.dumps(data, indent=1, sort_keys=True) + "\n", mode=0o400)


def load_protected(run_dir: str | os.PathLike) -> Protected:
    """The protected paths of the run folder `run_dir`. Raises `OSError` when the file
    can't be read and `ValueError` when it isn't one."""
    with open(Path(run_dir) / PROTECTED, encoding="utf-8") as fh:
        data = json.load(fh)
    try:
        if data["protected"] != PROTECTED_FORMAT:
            raise ValueError(f"format {data['protected']!r}, not {PROTECTED_FORMAT}")
        entries = tuple(
            ProtectedPath(_text(e["kind"]), _text(e["path"]), _text(e["real"]),
                          tuple((_text(x["path"]), _text(x["real"]))
                                for x in e["exceptions"]))
            for e in data["entries"])
        run = _text(data["run"])
        work = data.get("work") or os.path.join(run, _work_name())
        return Protected(_text(data["snapshot"]), run, entries, _text(work))
    except (KeyError, TypeError) as exc:
        raise ValueError(f"{run_dir}'s {PROTECTED} is not a protected paths file "
                         f"({exc})") from None


def record_session(run_dir: str | os.PathLike, harness: str, session_id: str, *,
                   at: float | None = None) -> bool:
    """Write the session that runs in the seat of the run folder `run_dir` to the runs
    ledger beside the snapshots (`snapshot.RUNS_LEDGER`), unless the ledger names it
    already: one line, `session`, `harness`, `snapshot` (the snapshot's folder name), `run`
    (the launch id) and `at`, appended in one write so seats writing at once don't mix
    their lines; the ledger never rolls over. Returns whether it wrote. Raises ValueError when `run_dir` is not a run
    folder of a snapshot and `OSError` when the ledger can't be written."""
    import time

    run = Path(run_dir)
    if not run.is_absolute() or run.parent.name != snapshot.RUNS_DIR:
        raise ValueError(f"{run} is not a snapshot's run folder")
    snapshot_dir = run.parent.parent
    ledger = snapshot_dir.parent / snapshot.RUNS_LEDGER
    if not snapshot_dir.is_dir():
        raise ValueError(f"{run} is not a snapshot's run folder")
    if session_id in snapshot.sessions_in_ledger(ledger):
        return False
    from moxi import files

    files.append_record(ledger, {"session": session_id, "harness": harness,
                                 "snapshot": snapshot_dir.name, "run": run.name,
                                 "at": time.time() if at is None else at},
                        max_bytes=None, durable=True)
    return True


def _text(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise TypeError(f"{value!r} is not a path or kind")
    return value


__all__ = [
    # keep-sorted start
    "CONFIG_MODULES",
    "HISTORY",
    "KINDS",
    "KIND_GIT",
    "KIND_HISTORY",
    "KIND_MODULE",
    "KIND_NOTES",
    "KIND_REPO",
    "KIND_TRANSCRIPTS",
    "KIND_WORKTREE",
    "NOTES_INTERFACE",
    "PROTECTED",
    "PROTECTED_FORMAT",
    "Protected",
    "ProtectedPath",
    "RUN_DATA_DIR",
    "RUN_LOCK",
    "RUN_RUNTIME_DIR",
    "RUN_STATE_DIR",
    "SNAPSHOT_ENV",
    "SnapshotPlan",
    "SnapshotRun",
    "cut_list_roots",
    "load_protected",
    "make_snapshot_run",
    "protected_paths",
    "record_session",
    "snapshot_plan",
    "write_protected",
    # keep-sorted end
]
