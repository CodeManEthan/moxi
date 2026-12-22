"""The optional OS sandbox of a snapshot seat: memory's half.

A seat may run its shell commands in an operating-system sandbox, a second fence behind
the snapshot-read guard and the after-run check. It is off by default, runs on Linux and
macOS only, and the launcher puts it in place through the harness's own command sandbox
(Claude Code's, in this version). On Windows the guard and the after-run check stand
alone, and a sandboxed run is refused. Memory gives the launcher what the sandbox must
reach and the probe that shows it holds; the launcher writes the harness's settings.

**What a sandboxed command can reach** (`sandbox_rules`), read from the run's protected
paths (`snapshot_seat.load_protected`), each path as written and as its real path:

- `hidden`, no read and no write: every protected entry of kind notes, module, repo,
  worktree, git and history that exists, and the run's canary. Memory's data folder,
  which holds the snapshots, is among them, so the snapshot and its runs are hidden but
  for the parts opened back below. `missing` names each such entry that doesn't exist.
- `read_only`, opened back inside it: the snapshot's `cache/` (the frozen index),
  `config/`, `cut-list.jsonl` and `notes/`.
- `read_write`, opened back: the run's `state/`, `data/` and `runtime/`, where memory's
  homes point in the seat, and the run clone's folder the seat works in.
- `transcripts`, read-only and not hidden: the protected entries of kind transcripts,
  which the seat's `moxi sessions read` reads up to each file's cut-list byte. The
  sandbox adds nothing for transcripts; the transcript-read guard and the cut list keep
  them, as on Windows.
- `settings_dirs`, kept from writes: the harness settings folders in the run's clone
  (`work/.claude/` and the clone root's), which `make_snapshot_run` makes before the
  launch so a rule naming them holds on Linux too.

**The canary** (`CANARY`) is a file of a random token at the top of a sandboxed run
folder. It lies in memory's hidden data folder outside every opened part, so a command
inside the sandbox can't read it, and its presence marks the run as sandboxed for the
guard and the after-run check.

**The probe** (`probe_sandbox`, `moxi memory snapshot probe`) tries to read the canary,
writes and reads back a file in the run's `state/`, and appends one line with what each
got to the run's `state/sandbox-signs.jsonl` (`SIGNS`): kind `launch` from the launch's
probe turn, kind `seat` from every memory command that starts in a sandboxed seat
(`SNAPSHOT_SANDBOXED_ENV` set). A seat command that can read the canary runs outside
the sandbox and refuses (`seat_refusal`). The launch's line also holds the SHA-256 of each
harness settings file the seat's harness reads, as the launch left them, which the
after-run check compares with the files at the run's end.

The sandbox fences a test agent's reach; it is no defence against the agent, which can
write the signs file in its own `state/`.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import secrets
import sys
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import snapshot, snapshot_seat
from .snapshot import Refused
from .snapshot_guard import SNAPSHOT_ENV

#: The variable a launch sets to `1` in a sandboxed seat.
SNAPSHOT_SANDBOXED_ENV = "MOXI_MEMORY_SNAPSHOT_SANDBOXED"
#: The run folder's canary file, and its record of the sandbox at launch.
CANARY = "canary"
RECORD = "sandbox.json"
RECORD_FORMAT = 1
#: The probe lines, in the run's `state/`.
SIGNS = "sandbox-signs.jsonl"
#: The kinds of probe line.
KIND_LAUNCH = "launch"
KIND_SEAT = "seat"
PROBE_KINDS = (KIND_LAUNCH, KIND_SEAT)
#: What a probe's read of the canary got.
CANARY_READ = "read"
CANARY_REFUSED = "refused"
#: The protected kinds the sandbox hides.
HIDDEN_KINDS = (snapshot_seat.KIND_GIT, snapshot_seat.KIND_HISTORY, snapshot_seat.KIND_MODULE,
                snapshot_seat.KIND_NOTES, snapshot_seat.KIND_REPO,
                snapshot_seat.KIND_WORKTREE)
#: The snapshot's parts opened back read-only.
OPENED = (snapshot.CACHE_DIR, snapshot.CONFIG_DIR, snapshot.CUT_LIST, snapshot.NOTES_DIR)
#: The run's parts opened back read and write, besides the run clone's folder.
RUN_PARTS = (snapshot_seat.RUN_DATA_DIR, snapshot_seat.RUN_RUNTIME_DIR,
             snapshot_seat.RUN_STATE_DIR)
#: The harness whose command sandbox this version uses, its settings folder in a project,
#: and the settings files it reads there and in its own folder.
HARNESS = "claude"
SETTINGS_DIR = ".claude"
SETTINGS_FILES = ("settings.json", "settings.local.json")
#: The systems the sandbox runs on.
SYSTEMS = ("darwin", "linux")


@dataclass(frozen=True)
class SandboxRules:
    """What a sandboxed command of the run `run_dir` can reach (`sandbox_rules`). Each
    list holds every path as written and as its real path, where they differ."""

    run_dir: str
    canary: str
    hidden: tuple[str, ...]
    read_only: tuple[str, ...]
    read_write: tuple[str, ...]
    transcripts: tuple[str, ...]
    settings_dirs: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()


@dataclass(frozen=True)
class SandboxProbe:
    """What one probe got: its kind, its run (`launch`, the launch id), its time, its read
    of the canary (`CANARY_READ` or `CANARY_REFUSED`, with `canary_says`: an error's name
    or `empty`), whether a file in the run's `state/` was written and read back, and the
    signs file its line went to."""

    kind: str
    launch: str
    at: float
    canary: str
    canary_says: str
    run_written: bool
    run_read: bool
    signs: Path
    settings: Mapping[str, str | None] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        """The canary refused, and the run written and read."""
        return self.canary == CANARY_REFUSED and self.run_written and self.run_read

    def failed(self) -> list[str]:
        """Each part that failed, as a phrase."""
        out = []
        if self.canary != CANARY_REFUSED:
            out.append("the canary was read")
        if not self.run_written:
            out.append("the run's state/ could not be written")
        elif not self.run_read:
            out.append("the run's state/ could not be read back")
        return out

    def line(self) -> dict[str, Any]:
        out: dict[str, Any] = {"kind": self.kind, "launch": self.launch, "at": self.at,
                               "canary": self.canary, "canary_says": self.canary_says,
                               "run_written": self.run_written, "run_read": self.run_read}
        if self.kind == KIND_LAUNCH:
            out["settings"] = dict(self.settings)
        return out


# -- the run folder, at launch ----------------------------------------------------------

def supported() -> bool:
    """Whether this system runs the sandbox: Linux and macOS."""
    return _platform().startswith(SYSTEMS)


def _platform() -> str:
    return sys.platform


def refuse_unsupported() -> None:
    """Raise `Refused` on a system the sandbox doesn't run on."""
    if not supported():
        raise Refused(f"a seat's OS sandbox runs on Linux and macOS, not {_platform()}; "
                      "here the snapshot-read guard and the after-run check stand alone",
                      "launch the seat with the sandbox off")


def prepare(run_dir: Path, protected: snapshot_seat.Protected, seat_dir: Path) -> None:
    """Make a run folder sandboxed: its canary, the harness settings folders in the run
    clone (`settings_dirs`), and its record (`RECORD`) of the hidden entries missing at
    launch. Called by `make_snapshot_run` with `sandboxed`."""
    from moxi import files

    files.atomic_write(run_dir / CANARY, secrets.token_hex(16) + "\n", mode=0o600)
    work = Path(protected.work_dir)
    made = []
    for settings_dir in _settings_dirs(work, seat_dir):
        os.makedirs(settings_dir, mode=0o700, exist_ok=True)
        made.append(str(settings_dir))
    missing = [e.path for e in protected.entries
               if e.kind in HIDDEN_KINDS and not _exists(e)]
    files.atomic_write(run_dir / RECORD, json.dumps(
        {"sandbox": RECORD_FORMAT, "settings_dirs": made, "missing": missing},
        indent=1, sort_keys=True) + "\n", mode=0o600)


def _settings_dirs(work: Path, seat_dir: Path) -> list[Path]:
    """The run clone folder's settings folder, and the settings folder of the clone root
    the seat works in, where that root is not the clone folder itself."""
    out = [work / SETTINGS_DIR]
    rel = os.path.relpath(os.path.normpath(seat_dir), os.path.normpath(work))
    if rel not in (os.curdir, os.pardir) and not rel.startswith(os.pardir + os.sep):
        out.append(work / Path(rel).parts[0] / SETTINGS_DIR)
    return out


def _exists(entry: snapshot_seat.ProtectedPath) -> bool:
    return os.path.lexists(entry.path) or os.path.lexists(entry.real)


def sandboxed(run_dir: str | os.PathLike) -> bool:
    """Whether the run `run_dir` is sandboxed: its canary is there, seen from outside the
    sandbox."""
    return os.path.lexists(Path(run_dir) / CANARY)


def record(run_dir: str | os.PathLike) -> dict[str, Any]:
    """The run's sandbox record, or an empty one when it doesn't read."""
    try:
        with open(Path(run_dir) / RECORD, encoding="utf-8") as fh:
            found = json.load(fh)
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def record_sandbox_launch(run_dir: str | os.PathLike, *, harness: str, version: str) -> None:
    """Note in the run's sandbox record the harness and the version the launch read, which
    the after-run check sets beside the version the run's transcripts record. Raises
    `Refused` for a run that isn't sandboxed."""
    from moxi import files

    run = Path(run_dir)
    if not sandboxed(run):
        raise Refused(f"the run {run} is not sandboxed: it has no canary",
                      "make the run with make_snapshot_run(..., sandboxed=True)")
    found = record(run)
    found["launch"] = {"harness": harness, "version": version}
    files.atomic_write(run / RECORD, json.dumps(found, indent=1, sort_keys=True) + "\n",
                       mode=0o600)


# -- what a sandboxed command can reach -------------------------------------------------

def sandbox_rules(run_dir: str | os.PathLike) -> SandboxRules:
    """What a sandboxed command of the run `run_dir` can reach, read from its protected
    paths. Reads, and writes nothing. Raises `Refused` when the run's protected paths
    don't read or the run isn't sandboxed."""
    run = Path(run_dir)
    try:
        protected = snapshot_seat.load_protected(run)
    except (OSError, ValueError) as exc:
        raise Refused(f"the run folder {run}'s protected paths can't be read ({exc})",
                      "make the run again") from None
    if not sandboxed(run):
        raise Refused(f"the run {run} is not sandboxed: it has no canary",
                      "make the run with make_snapshot_run(..., sandboxed=True)")
    hidden: dict[str, None] = {}
    transcripts: dict[str, None] = {}
    missing: list[str] = []
    for entry in protected.entries:
        if entry.kind == snapshot_seat.KIND_TRANSCRIPTS:
            transcripts.update(dict.fromkeys(_forms(entry.path, entry.real)))
        elif entry.kind in HIDDEN_KINDS:
            if _exists(entry):
                hidden.update(dict.fromkeys(_forms(entry.path, entry.real)))
            else:
                missing.append(entry.path)
    canary = str(run / CANARY)
    hidden.update(dict.fromkeys(_both(canary)))
    snap = Path(protected.snapshot_dir)
    read_only = _all(snap / part for part in OPENED)
    read_write = _all([*(run / part for part in RUN_PARTS), Path(protected.work_dir)])
    dirs = [d for d in record(run).get("settings_dirs") or () if isinstance(d, str)]
    return SandboxRules(run_dir=str(run), canary=canary, hidden=tuple(hidden),
                        read_only=read_only, read_write=read_write,
                        transcripts=tuple(transcripts), settings_dirs=_all(dirs),
                        missing=tuple(missing))


def _forms(written: str, real: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys((written, real)))


def _both(path: str | os.PathLike) -> tuple[str, ...]:
    """`path` as written (absolute) and as its real path, once each."""
    written = os.path.normpath(os.path.abspath(os.fspath(path)))
    try:
        real = os.path.realpath(written)
    except (OSError, ValueError):
        real = written
    return tuple(dict.fromkeys((written, real)))


def _all(paths: Iterable[str | os.PathLike]) -> tuple[str, ...]:
    out: dict[str, None] = {}
    for path in paths:
        out.update(dict.fromkeys(_both(path)))
    return tuple(out)


# -- the probe --------------------------------------------------------------------------

def probe_sandbox(run_dir: str | os.PathLike, *, kind: str,
                  env: Mapping[str, str] | None = None, cwd: str | None = None
                  ) -> SandboxProbe:
    """Probe the sandbox from inside the seat of the run `run_dir` and append the line to
    its `state/sandbox-signs.jsonl`. `kind` is `launch` or `seat`. A `launch` line also
    holds the SHA-256 of each harness settings file the seat reads (None for one that
    isn't there), found with `env` (`os.environ` when None) and the working folder `cwd`
    (the process's when None). Raises `ValueError` for another kind and `OSError` when the
    line can't be written."""
    from moxi import files

    if kind not in PROBE_KINDS:
        raise ValueError(f"a probe's kind is launch or seat, not {kind!r}")
    run = Path(run_dir)
    canary, says = _try_canary(run / CANARY)
    written, read = _try_run(run / snapshot_seat.RUN_STATE_DIR)
    settings: dict[str, str | None] = {}
    if kind == KIND_LAUNCH:
        env = os.environ if env is None else env
        settings = {path: digest(path) for path in watched_settings(run, env=env, cwd=cwd)}
    found = SandboxProbe(kind=kind, launch=run.name, at=time.time(), canary=canary,
                         canary_says=says, run_written=written, run_read=read,
                         signs=run / snapshot_seat.RUN_STATE_DIR / SIGNS, settings=settings)
    files.append_record(found.signs, found.line(), max_bytes=None, durable=True)
    return found


def _try_canary(path: Path) -> tuple[str, str]:
    """The canary read: `read` when its token came back, else `refused` with why. A
    sandbox may hide it as missing, refuse it, or put an empty file in its place."""
    try:
        with open(path, "rb") as fh:
            data = fh.read(4096)
    except OSError as exc:
        return CANARY_REFUSED, errno.errorcode.get(exc.errno or 0, type(exc).__name__)
    return (CANARY_READ, "its token") if data.strip() else (CANARY_REFUSED, "empty")


def _try_run(state_dir: Path) -> tuple[bool, bool]:
    """Write a file of a fresh token in the run's `state/` and read it back; then take it
    away."""
    from moxi import files

    token = secrets.token_hex(8)
    path = state_dir / f".sandbox-probe-{os.getpid()}-{token}"
    try:
        files.atomic_write(path, token, mode=0o600)
    except OSError:
        return False, False
    try:
        with open(path, encoding="utf-8") as fh:
            read = fh.read() == token
    except OSError:
        read = False
    try:
        os.unlink(path)
    except OSError:
        pass
    return True, read


def watched_settings(run_dir: str | os.PathLike, *, env: Mapping[str, str],
                     cwd: str | None = None) -> list[str]:
    """The harness settings files a sandboxed seat's harness reads and its sandbox could
    widen by: those in the run clone folder's and each clone root's settings folder, in the
    working folder `cwd`'s where it lies in the clone, and in the harness's own folder."""
    work = snapshot_seat.load_protected(run_dir).work_dir
    settings_dirs: dict[str, None] = {}
    for settings_dir in _settings_dirs(Path(work), Path(cwd or os.getcwd())):
        settings_dirs[str(settings_dir)] = None
    here = os.path.normpath(os.path.abspath(cwd or os.getcwd()))
    if _within(here, work):
        settings_dirs[os.path.join(here, SETTINGS_DIR)] = None
    home = harness_home(env)
    if home is not None:
        settings_dirs[str(home)] = None
    return [os.path.join(d, name) for d in settings_dirs for name in SETTINGS_FILES]


def harness_home(env: Mapping[str, str]) -> Path | None:
    """The sandboxed harness's own folder in `env`, or None when nothing places it."""
    from moxi import harnesses

    try:
        return harnesses.own_dir(HARNESS, env)
    except LookupError:
        return None


def is_settings_file(path: str, *, work_dir: str, env: Mapping[str, str]) -> bool:
    """Whether `path` (absolute) is a harness settings file the sandbox could widen by: one
    of `SETTINGS_FILES` in a settings folder under the run clone's folder `work_dir`, or
    in the harness's own folder. Compared as written and by real path."""
    forms = _both(path)
    if os.path.basename(forms[0]) not in SETTINGS_FILES:
        return False
    home = harness_home(env)
    homes = _both(home) if home is not None else ()
    works = _both(work_dir) if work_dir else ()
    for form in forms:
        parent = os.path.dirname(form)
        if parent in homes:
            return True
        if os.path.basename(parent) == SETTINGS_DIR and any(_within(form, w) for w in works):
            return True
    return False


def _within(path: str, top: str) -> bool:
    rel = os.path.relpath(os.path.normpath(path), os.path.normpath(top))
    return rel != os.pardir and not rel.startswith(os.pardir + os.sep)


def digest(path: str) -> str | None:
    """The SHA-256 of the file at `path`, None when it isn't there, or `unreadable: ...`."""
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except FileNotFoundError:
        return None
    except OSError as exc:
        return f"unreadable: {exc.strerror or exc}"


def read_signs(run_dir: str | os.PathLike) -> list[dict[str, Any]]:
    """Each line of the run's signs file that reads as one, in order."""
    out = []
    try:
        text = (Path(run_dir) / snapshot_seat.RUN_STATE_DIR / SIGNS).read_text(
            encoding="utf-8")
    except OSError:
        return out
    for raw in text.splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if isinstance(line, dict) and line.get("kind") in PROBE_KINDS:
            out.append(line)
    return out


# -- a command in a sandboxed seat ------------------------------------------------------

def seat_run(env: Mapping[str, str]) -> str:
    """The run folder `SNAPSHOT_ENV` names in `env`, or an empty string outside a seat."""
    return (env.get(SNAPSHOT_ENV) or "").strip()


def seat_sandboxed(env: Mapping[str, str]) -> bool:
    """Whether `env` is a sandboxed seat's: `SNAPSHOT_SANDBOXED_ENV` set, not `0`."""
    return (env.get(SNAPSHOT_SANDBOXED_ENV) or "").strip() not in ("", "0")


def seat_refusal(env: Mapping[str, str]) -> str | None:
    """For a memory command starting in a sandboxed seat: probe first, kind `seat`, and
    give the refusal when the command can read the canary (it runs outside the sandbox),
    the seat names no run folder, or the line can't be written; None to go on. Outside a
    sandboxed seat it probes nothing and gives None."""
    if not seat_sandboxed(env):
        return None
    run = seat_run(env)
    if not run:
        return (f"this seat is sandboxed ({SNAPSHOT_SANDBOXED_ENV} is set), and "
                f"{SNAPSHOT_ENV} names no run folder")
    try:
        found = probe_sandbox(run, kind=KIND_SEAT, env=env)
    except OSError as exc:
        return (f"this seat is sandboxed, and its probe's line can't be written "
                f"({exc.strerror or exc})")
    if found.canary == CANARY_READ:
        return ("this seat is sandboxed, and this command can read the run's canary, so it "
                "runs outside the sandbox; run it from the seat's own shell")
    return None


__all__ = [
    # keep-sorted start
    "CANARY",
    "CANARY_READ",
    "CANARY_REFUSED",
    "HARNESS",
    "HIDDEN_KINDS",
    "KIND_LAUNCH",
    "KIND_SEAT",
    "OPENED",
    "PROBE_KINDS",
    "RECORD",
    "RECORD_FORMAT",
    "RUN_PARTS",
    "SETTINGS_DIR",
    "SETTINGS_FILES",
    "SIGNS",
    "SNAPSHOT_SANDBOXED_ENV",
    "SYSTEMS",
    "SandboxProbe",
    "SandboxRules",
    "digest",
    "harness_home",
    "is_settings_file",
    "prepare",
    "probe_sandbox",
    "read_signs",
    "record",
    "record_sandbox_launch",
    "refuse_unsupported",
    "sandbox_rules",
    "sandboxed",
    "seat_refusal",
    "seat_run",
    "seat_sandboxed",
    "supported",
    "watched_settings",
    # keep-sorted end
]
