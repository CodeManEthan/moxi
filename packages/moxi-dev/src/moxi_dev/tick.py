"""The scheduled tick, and the numbers its copies on each machine share with the code that
reads what they write.

A tick runs from a copy of this file that `moxi-dev timed schedule` puts in the machine's
run directory, beside the machine's settings, `schedule.json`, and the run tree,
`tree/`. It imports the standard library only, so a commit that breaks moxi-dev can't
stop the next tick from bringing in its fix. `TICK_VERSION` is raised with any change to
this file; each tick file records it, and `moxi-dev timed show` prints a machine's
newest tick's version beside this one, marked `run schedule again` when older.
`TICK_FORMAT` is the tick files' format and `STAMP_FORMAT` the stamp's, each written in
its file's `format` field.

`schedule.json` holds `format` (`SCHEDULE_FORMAT`), `machine`, `source` (the tree
`schedule` ran from), `has_git` (whether the source is a git clone), `record_dir` (or
null: the clone's own), `slack`, `idle_line` (or null: the verb's default), `takes` (a
host's name to its results folder), `writes_stamp` (whether this machine writes the
stamp), and the absolute paths `uv`, `git` (null with no git) and `python`, with
`python_version`. The run and the take step (`main`'s steps 4 and 5) are `<uv> run
--locked --python <python>`, so uv makes or reuses the run tree's `.venv` on that Python,
never on its own default. Each line the tick reads from the run ends at its `\\n` or
`\\r\\n`, and neither is part of the line.

`tick.py --stamp-only` writes the stamp, `.moxi-dev-stamp.json` at the source's root:
its `format`, main's commit, the time it was written, the object hash git names (`sha1`
or `sha256`), and the manifest, every entry of the commit's tree from `git ls-tree -r -z
--full-tree` with its mode, type, hash and path. The writer holds its own lock,
`.moxi-dev/stamp.lock` in the source (`fcntl.flock`), waiting at most 60 s for it; inside
it, it reads main again and writes only when the stamp is missing, doesn't parse, or
names another commit, to `.moxi-dev/stamp.<pid>.part`, then renamed into place. So a
writer that started before another stamped a newer main finds that stamp and leaves it.
On Windows the lock is byte 0 of the same file (`msvcrt`), tried every 0.2 s for the
same 60 s.

On a source with no git, the run tree is the verified copy (`copy_tree`): its tracked
part is derived from the stamp alone, whatever an earlier copy did or left. Every path is
verified before any is written, and what is removed is found by comparing the run tree
with the stamp's manifest, so a copy that ends early changes nothing a run could
measure, and the next copy that verifies leaves exactly its manifest's paths.

On Windows the tick also loads `tick_win.py`, a copy of the core's `_win.py` that
`schedule` writes beside this file, for the run's Job Object; it is the only file the
tick loads besides the standard library, and only there. Every replace the tick makes is
tried again for up to 1 s when refused, its children start with no window, and the copy
makes regular files only and compares their bytes alone, since Windows keeps no
executable bit.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import hashlib
import importlib.util
import json
import math
import os
import re
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

try:
    import fcntl
except ImportError:                     # Windows: the run lock is `msvcrt`'s there
    fcntl = None
try:
    import msvcrt
except ImportError:
    msvcrt = None

TICK_VERSION = 7
TICK_FORMAT = 1
STAMP_FORMAT = 1
SCHEDULE_FORMAT = 1
#: The stamp, at the source tree's root: the commit a synced tree holds, and every
#: tracked path's mode and blob hash.
STAMP_NAME = ".moxi-dev-stamp.json"
SCHEDULE_JSON = "schedule.json"
STAMP_LOCK = Path(".moxi-dev") / "stamp.lock"
STAMP_WAIT_S = 60.0
STAMP_POLL_S = 0.2
HASHES = ("sha1", "sha256")
#: On Windows a replace refused (`PermissionError`) is tried again every
#: `REPLACE_POLL_S` for up to `REPLACE_RETRY_S`, as the core's own writes are.
REPLACE_RETRY_S = 1.0
REPLACE_POLL_S = 0.05
#: Whether the tick takes its Windows forms: the run in a Job Object, the lock's token,
#: the copy of regular files compared by bytes alone, the replace tried again.
WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000
#: What every child but the run is started with: no window on Windows, nothing elsewhere.
_NO_WINDOW = {"creationflags": CREATE_NO_WINDOW} if os.name == "nt" else {}

_clock = time.monotonic
_sleep = time.sleep


class TickError(Exception):
    """A step failed for a cause a person must clear; the message says why."""


class StampError(TickError):
    """The stamp couldn't be written; the message says why."""


class CopyError(TickError):
    """The verified copy failed for a cause a person must clear (exit 2)."""


class NotSettled(Exception):
    """The synced tree doesn't match its stamp yet; the message is the cause."""


class Settings:
    """`schedule.json`, read (module doc)."""

    def __init__(self, run_dir: Path, data: dict) -> None:
        if data.get("format") != SCHEDULE_FORMAT:
            raise ValueError(f"format {data.get('format')!r} is not {SCHEDULE_FORMAT}")
        self.run_dir = run_dir
        self.tree = run_dir / "tree"
        self.machine = str(data["machine"])
        self.source = Path(data["source"])
        self.has_git = bool(data["has_git"])
        self.record_dir = Path(data["record_dir"]) if data.get("record_dir") else None
        self.slack = float(data.get("slack") or 1)
        self.idle_line = data.get("idle_line")
        self.takes = {str(name): Path(where)
                      for name, where in (data.get("takes") or {}).items()}
        self.writes_stamp = bool(data.get("writes_stamp"))
        self.uv = str(data["uv"])
        self.git = str(data["git"]) if data.get("git") else None
        self.python = str(data["python"])


def read_settings(run_dir: Path) -> Settings:
    """The run directory's `schedule.json`; ValueError naming why when it can't be used."""
    where = run_dir / SCHEDULE_JSON
    try:
        data = json.loads(where.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise TypeError("not an object")
        return Settings(run_dir, data)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"{where}: {exc}") from exc


def now_utc() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def _iso(at: datetime.datetime) -> str:
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


def _git(git: str, cwd: Path, *args: str) -> str:
    """git's stdout; TickError with its stderr when it fails."""
    proc = subprocess.run([git, *args], cwd=cwd, capture_output=True, check=False,
                          **_NO_WINDOW)
    if proc.returncode != 0:
        why = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        raise TickError(f"git {' '.join(args)}: {why[-1] if why else proc.returncode}")
    return proc.stdout.decode("utf-8", "surrogateescape")


# --- the stamp -------------------------------------------------------------------------

def manifest_of(git: str, source: Path, commit: str) -> list[dict[str, str]]:
    """Every entry of `commit`'s tree, as `git ls-tree -r -z --full-tree` lists it."""
    out = _git(git, source, "ls-tree", "-r", "-z", "--full-tree", commit)
    entries = []
    for item in out.split("\0"):
        if not item:
            continue
        head, path = item.split("\t", 1)
        mode, kind, digest = head.split(" ")
        entries.append({"mode": mode, "type": kind, "hash": digest, "path": path})
    return entries


def read_stamp(source: Path) -> dict | None:
    """The source's stamp, or None when it is missing or doesn't parse as an object."""
    try:
        data = json.loads((source / STAMP_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _replace(src: Path, dst: Path) -> None:
    """`os.replace`; on Windows one refused is tried again for up to `REPLACE_RETRY_S`,
    since a virus scanner or a sync can hold the target open for a moment."""
    began = _clock()
    while True:
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if not WINDOWS or _clock() - began >= REPLACE_RETRY_S:
                raise
            _sleep(REPLACE_POLL_S)


def _try_lock(fd: int) -> None:
    """Lock the file open on `fd` without waiting: `flock`, or byte 0 with `msvcrt` where
    there is no `fcntl`. OSError when another holds it."""
    if fcntl is not None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    else:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)


def _unlock(fd: int) -> None:
    """Let go of byte 0's `msvcrt` lock before the file is closed (an `flock` ends with
    its descriptor)."""
    if fcntl is None and msvcrt is not None:
        os.lseek(fd, 0, os.SEEK_SET)
        with contextlib.suppress(OSError):
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)


def _hold_stamp_lock(source: Path, wait_s: float) -> int:
    lock = source / STAMP_LOCK
    lock.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o644)
    if fcntl is None and msvcrt is None:
        return fd
    began = _clock()
    while True:
        try:
            _try_lock(fd)
            return fd
        except OSError:
            if _clock() - began >= wait_s:
                os.close(fd)
                raise StampError(f"another stamp writer held its lock for {wait_s:g} s") \
                    from None
            _sleep(STAMP_POLL_S)


def write_stamp(git: str, source: Path, *, wait_s: float = STAMP_WAIT_S) -> tuple[str, bool]:
    """Bring the source's stamp to main's commit under the stamp's lock (module doc); the
    commit and whether a stamp was written. TickError when it can't."""
    fd = _hold_stamp_lock(source, wait_s)
    try:
        commit = _git(git, source, "rev-parse", "--verify", "refs/heads/main^{commit}").strip()
        held = read_stamp(source)
        if held is not None and held.get("format") == STAMP_FORMAT \
                and held.get("commit") == commit:
            return commit, False
        algo = _git(git, source, "rev-parse", "--show-object-format").strip() or "sha1"
        stamp = {"format": STAMP_FORMAT, "commit": commit, "written": _iso(now_utc()),
                 "hash": algo, "manifest": manifest_of(git, source, commit)}
        part = source / STAMP_LOCK.parent / f"stamp.{os.getpid()}.part"
        try:
            part.write_text(json.dumps(stamp, separators=(",", ":")), encoding="utf-8")
            _replace(part, source / STAMP_NAME)
        except OSError as exc:
            part.unlink(missing_ok=True)
            raise StampError(f"writing {STAMP_NAME}: {exc}") from exc
        return commit, True
    finally:
        _unlock(fd)
        os.close(fd)


# --- the verified copy -----------------------------------------------------------------

#: Directories the copy never enters or removes, at any depth: what the run builds.
KEPT_NAMES = frozenset({".venv", ".moxi-dev", "__pycache__", ".pytest_cache", ".ruff_cache",
                        "node_modules"})
#: The run tree's commit file, which `moxi-dev timed` reads in a tree with no git.
TREE_COMMIT = Path(".moxi-dev") / "timed" / "commit.json"
SYMLINK_MODE = "120000"
EXEC_MODE = "100755"
FILE_MODES = ("100644", EXEC_MODE)


def blob_hash(data: bytes, algo: str) -> str:
    """The object id git gives `data` as a blob."""
    digest = hashlib.new(algo)
    digest.update(b"blob %d\0" % len(data))
    digest.update(data)
    return digest.hexdigest()


def _load_stamp(source: Path) -> tuple[str, str, list[dict[str, str]]]:
    """The stamp's commit, hash and manifest (the copy's step 2)."""
    try:
        text = (source / STAMP_NAME).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise NotSettled("stamp missing") from None
    except OSError as exc:
        raise CopyError(f"reading {STAMP_NAME}: {exc}") from exc
    try:
        stamp = json.loads(text)
    except ValueError:
        raise NotSettled("stamp unreadable") from None
    if not isinstance(stamp, dict):
        raise NotSettled("stamp unreadable")
    if stamp.get("format") != STAMP_FORMAT:
        raise CopyError(f"stamp format {stamp.get('format')} unknown to tick {TICK_VERSION}; "
                        f"run schedule again")
    commit, algo, manifest = stamp.get("commit"), stamp.get("hash", "sha1"), stamp.get("manifest")
    if not (isinstance(commit, str) and commit and algo in HASHES and isinstance(manifest, list)
            and all(isinstance(row, dict) and all(isinstance(row.get(key), str) for key in (
                "mode", "type", "hash", "path")) for row in manifest)):
        raise NotSettled("stamp unreadable")
    for row in manifest:
        path, parts = row["path"], row["path"].split("/")
        if row["type"] == "commit" or row["mode"] == "160000":
            raise CopyError(f"submodule entry: {path}")
        if row["mode"] not in (*FILE_MODES, SYMLINK_MODE):
            raise CopyError(f"mode {row['mode']} unknown: {path}")
        if WINDOWS and row["mode"] == SYMLINK_MODE:
            raise CopyError(f"{path} is a symbolic link, which the copy doesn't make on "
                            f"Windows")
        if any(part in ("", ".", "..") for part in parts):
            raise CopyError(f"path outside the tree: {path}")
        kept = next((part for part in parts if part in KEPT_NAMES), None)
        if kept is not None:
            raise CopyError(f"tracked path under {kept}: {path}")
    return commit, algo, manifest


def _verify(source: Path, manifest: list[dict[str, str]], algo: str) -> dict[str, bytes]:
    """Each manifest path's bytes, read once from the synced tree and checked against the
    manifest (the copy's step 3); NotSettled at the first that is missing or differs."""
    held = {}
    for row in manifest:
        path = row["path"]
        where = source / path
        try:
            mode = os.lstat(where).st_mode
            if row["mode"] == SYMLINK_MODE:
                if not stat.S_ISLNK(mode):
                    raise NotSettled(f"differs {path}")
                data = os.fsencode(os.readlink(where))
            else:
                if not stat.S_ISREG(mode):
                    raise NotSettled(f"differs {path}")
                data = where.read_bytes()
        except (FileNotFoundError, NotADirectoryError):
            raise NotSettled(f"missing {path}") from None
        except OSError as exc:
            raise CopyError(f"reading {path}: {exc}") from exc
        if blob_hash(data, algo) != row["hash"]:
            raise NotSettled(f"differs {path}")
        held[path] = data
    return held


def _remove(path: Path) -> None:
    """Remove one file, symlink or directory of the run tree."""
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()


def _rename(part: Path, target: Path) -> None:
    _replace(part, target)


def _put(target: Path, make) -> None:
    """Make `target` by `make(part)` on a part file beside it, then rename; the part file
    is gone whether or not it lands."""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(f"{target.name}.{os.getpid()}.part")
    try:
        make(part)
        _rename(part, target)
    except BaseException:
        if part.is_symlink() or part.exists():
            part.unlink()
        raise


def _remove_extra(tree: Path, files: set[str], dirs: set[str]) -> None:
    """Remove what the manifest lacks (the copy's step 4)."""
    def visit(at: Path, prefix: str) -> None:
        with os.scandir(at) as listing:
            entries = sorted(listing, key=lambda entry: entry.name)
        for entry in entries:
            rel, where = prefix + entry.name, Path(entry.path)
            if not entry.is_dir(follow_symlinks=False):
                if rel not in files:
                    _remove(where)
            elif entry.name in KEPT_NAMES:
                continue
            elif rel in files:
                _remove(where)
            else:
                visit(where, rel + "/")
                if rel not in dirs and not any(where.iterdir()):
                    _remove(where)
    visit(tree, "")


def _write_tree(tree: Path, manifest: list[dict[str, str]], held: dict[str, bytes]) -> None:
    """Write each path whose bytes or mode differ from the kept bytes (the copy's step 5)."""
    for row in manifest:
        target, data = tree / row["path"], held[row["path"]]
        if row["mode"] == SYMLINK_MODE:
            if target.is_symlink() and os.fsencode(os.readlink(target)) == data:
                continue
            _put(target, lambda part, data=data: os.symlink(os.fsdecode(data), part))
            continue
        mode = 0o755 if row["mode"] == EXEC_MODE else 0o644
        # Windows keeps no executable bit, so there the bytes alone are compared.
        if not target.is_symlink() and target.is_file() \
                and (WINDOWS or bool(target.stat().st_mode & 0o111) == bool(mode & 0o111)) \
                and target.read_bytes() == data:
            continue

        def make(part: Path, data: bytes = data, mode: int = mode) -> None:
            part.write_bytes(data)
            os.chmod(part, mode)
        _put(target, make)


def copy_tree(source: Path, tree: Path) -> str:
    """Bring the run tree to the commit the synced source's stamp names, from the stamp
    alone; the commit. NotSettled when the source doesn't match its stamp yet, CopyError
    for a cause a person must clear.

    1. Remove the run tree's `commit.json`, so nothing measures until step 5 writes it.
    2. Read the stamp: missing or not parsing is not settled; an unknown `format`, a
       submodule entry, a path under a kept name (`KEPT_NAMES`), or on Windows a
       symbolic link (which a standard account can't make there) is a CopyError.
    3. Verify: read each manifest path once, hash it as git hashes a blob, compare, and
       keep the bytes; a symlink's bytes are its target. The first path missing or not
       matching ends the copy before anything is written.
    4. Remove every file and symlink of the run tree the manifest lacks, every directory
       standing where the manifest has a file, and every directory left empty that no
       manifest path lies under; the kept names are skipped whole, at any depth.
    5. Write each path whose bytes or mode differ (on Windows, whose bytes differ), from
       the kept bytes with the manifest's mode (part file, then rename), then
       `commit.json` the same way.
    A failure in step 4 or 5 is a CopyError, and leaves no `commit.json`.
    """
    try:
        tree.mkdir(parents=True, exist_ok=True)
        (tree / TREE_COMMIT).unlink(missing_ok=True)
    except OSError as exc:
        raise CopyError(str(exc)) from exc
    commit, algo, manifest = _load_stamp(source)
    held = _verify(source, manifest, algo)
    files = {row["path"] for row in manifest}
    dirs = {"/".join(path.split("/")[:end]) for path in files
            for end in range(1, path.count("/") + 1)}
    try:
        _remove_extra(tree, files, dirs)
        _write_tree(tree, manifest, held)
        body = json.dumps({"format": 1, "commit": commit}).encode()
        _put(tree / TREE_COMMIT, lambda part: part.write_bytes(body))
    except OSError as exc:
        raise CopyError(str(exc)) from exc
    return commit


# --- the tick --------------------------------------------------------------------------

#: The verb's environment names, written here once more since a tick imports nothing of
#: moxi-dev; a test ties each to `moxi_dev.testing`'s.
TIMED_LOCK_FD_ENV = "MOXI_TEST_TIMED_LOCK_FD"  # noqa: MX2 -- the tick runs from a copy that imports only the standard library
TIMED_LOCK_TOKEN_ENV = "MOXI_TEST_TIMED_LOCK_TOKEN"  # noqa: MX2 -- the tick runs from a copy that imports only the standard library
TIMED_SLACK_ENV = "MOXI_TEST_TIMED_SLACK"  # noqa: MX2 -- the tick runs from a copy that imports only the standard library
#: The run lock under a clone's git common dir, and under a run tree with no git.
COMMON_RUN_LOCK = Path("moxi-dev") / "timed" / ".run-lock"
TREE_RUN_LOCK = Path(".moxi-dev") / "timed" / ".run-lock"
RUN_BOUND_S = 35 * 60.0
KILL_GRACE_S = 30.0
#: Beside `tick.py` on Windows: the core's `_win.py`, copied by `schedule`.
TICK_WIN = "tick_win.py"
#: Where a tick with no console writes its lines, in the run directory, rolled to
#: `tick.log.1` past `TICK_LOG_ROLL_MIB`.
TICK_LOG = "tick.log"
TICK_LOG_ROLL_MIB = 5
SUMMARY_PREFIX = "moxi-dev timed: commit "
NOT_MEASURED = re.compile(r"(?:^|, )not measured ([0-9]+)(?: \(| \|)")
STEPS = ("lock", "stamp", "tree", "run", "take")


def not_measured(summary: str | None) -> int | None:
    """The not-measured count in a run's summary, or None when it has no count."""
    found = NOT_MEASURED.search(summary) if summary is not None else None
    return int(found.group(1)) if found is not None else None


class Tick:
    """One tick, scheduled or by hand (`main`'s doc)."""

    def __init__(self, settings: Settings, *, by_hand: bool, slack: float) -> None:
        self.settings, self.by_hand, self.slack = settings, by_hand, slack
        self.machine = settings.machine
        self.started = now_utc()
        self.steps = dict.fromkeys(STEPS, "skipped")
        self.failure: str | None = None
        self.not_settled: str | None = None
        self.summary: str | None = None
        self.commit: str | None = None
        self.needs_person = False
        self.cut = False
        self.run_exit: int | None = None
        self.fd: int | None = None
        #: On Windows, the holder line's token on the run lock this tick holds.
        self.token: str | None = None
        self.common_dir: Path | None = None

    def fail(self, step: str, reason: str, *, needs_person: bool = True) -> None:
        line = f"moxi-dev timed tick: {self.machine}: {step} failed: {reason}"
        print(line, flush=True)
        self.steps["tree" if step in ("checkout", "copy") else step] = "failed"
        self.failure = self.failure or line
        self.needs_person = self.needs_person or needs_person

    def go(self) -> int:
        try:
            if self.lock() and self.stamp() and self.tree():
                self.run()
                if not self.by_hand:
                    self.take()
            return self.finish()
        finally:
            if self.fd is not None:
                if self.token is not None:
                    _unlock(self.fd)
                os.close(self.fd)

    # step 1
    def lock(self) -> bool:
        settings = self.settings
        try:
            if settings.has_git:
                if not settings.git:
                    raise TickError("schedule.json names no git for a clone")
                self.common_dir = Path(_git(settings.git, settings.source, "rev-parse",
                                            "--path-format=absolute",
                                            "--git-common-dir").strip())
                path = self.common_dir / COMMON_RUN_LOCK
            else:
                path = settings.tree / TREE_RUN_LOCK
            if fcntl is None and msvcrt is None:
                raise TickError("this system has no file lock")
            path.parent.mkdir(parents=True, exist_ok=True)
            self.fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
            if fcntl is not None:
                try:
                    fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise TickError("another timed run is measuring in this clone") from None
            else:
                self.token = _lock_with_token(self.fd)
        except (TickError, OSError) as exc:
            self.fail("lock", str(exc))
            return False
        self.steps["lock"] = "ok"
        return True

    # step 2
    def stamp(self) -> bool:
        if self.by_hand or not self.settings.writes_stamp:
            return True
        try:
            if not self.settings.git:
                raise TickError("the source has no git")
            write_stamp(self.settings.git, self.settings.source)
        except (TickError, OSError) as exc:
            self.fail("stamp", str(exc))
            return False
        self.steps["stamp"] = "ok"
        return True

    # step 3
    def tree(self) -> bool:
        settings = self.settings
        if settings.has_git:
            try:
                _git(settings.git, settings.tree, "checkout", "--quiet", "--force",
                     "--detach", "main")
                self.commit = _git(settings.git, settings.tree, "rev-parse", "HEAD").strip()
            except (TickError, OSError) as exc:
                self.fail("checkout", str(exc))
                return False
        else:
            try:
                self.commit = copy_tree(settings.source, settings.tree)
            except NotSettled as exc:
                self.not_settled = str(exc)
                self.steps["tree"] = "not settled"
                _say(self.machine, f"not measured: tree not settled: {exc}")
                return False
            except (TickError, OSError) as exc:
                self.fail("copy", str(exc))
                return False
        self.steps["tree"] = "ok"
        return True

    # step 4
    def run(self) -> None:
        settings = self.settings
        cmd = self.run_cmd()
        env = self.run_env()
        job = None
        try:
            if WINDOWS:
                win = _load_win(settings.run_dir)
                if win.is_below_normal():
                    self.fail("run", "below normal priority; run schedule again")
                    self.run_exit = 2
                    return
                job = win.Job(kill_on_close=True)
                proc = job.start(cmd, cwd=settings.tree, env=env, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, creationflags=CREATE_NO_WINDOW)
            else:
                proc = subprocess.Popen(cmd, cwd=settings.tree, env=env,
                                        pass_fds=(self.fd,), stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, process_group=0)
        except TickError as exc:
            self.fail("run", f"could not start: {exc}")
            self.run_exit = 2
            return
        except OSError as exc:
            if job is not None:
                job.close()
            self.fail("run", f"could not start: {exc}", needs_person=False)
            self.run_exit = 2
            return
        try:
            code = self._wait(proc, job)
        finally:
            if job is not None:
                job.close()             # ends whatever the run left running
        if self.cut:
            self.fail("run", f"cut at {RUN_BOUND_S / 60:g} minutes", needs_person=False)
            self.run_exit = 1
        elif code in (0, 3):
            self.steps["run"] = "ok"
            self.run_exit = code
        else:
            self.fail("run", f"exit {code}", needs_person=False)
            self.run_exit = code if code in (1, 2) else 2

    def run_cmd(self) -> list[str]:
        """The run's command line (`main`'s doc, step 4)."""
        settings = self.settings
        cmd = [settings.uv, "run", "--locked", "--python", settings.python, "moxi-dev",
               "timed"]
        if not self.by_hand:
            cmd.append("--scheduled")
        cmd += ["--machine", self.machine]
        if settings.record_dir is not None:
            cmd += ["--record-dir", str(settings.record_dir)]
        if settings.idle_line is not None:
            cmd += ["--idle-line", f"{float(settings.idle_line):g}"]
        return cmd

    def _wait(self, proc: subprocess.Popen, job) -> int | None:
        """The run's exit, its output pumped to this tick's; None when it was cut at its
        bound."""
        reader = threading.Thread(target=self._pump, args=(proc,), daemon=True)
        reader.start()
        code = None
        try:
            code = proc.wait(timeout=RUN_BOUND_S)
        except subprocess.TimeoutExpired:
            self._stop(proc, job)
            self.cut = True
        except KeyboardInterrupt:
            self._stop(proc, job)
            raise
        reader.join(timeout=5)
        return code

    def run_env(self) -> dict[str, str]:
        """The run's environment: this tick's, its slack, and the run lock handed on, as
        the descriptor or, on Windows, the holder line's token."""
        env = {key: value for key, value in os.environ.items()
               if key not in (TIMED_LOCK_FD_ENV, TIMED_LOCK_TOKEN_ENV)}
        env[TIMED_SLACK_ENV] = f"{self.slack:g}"
        if self.token is not None:
            env[TIMED_LOCK_TOKEN_ENV] = self.token
        else:
            env[TIMED_LOCK_FD_ENV] = str(self.fd)
        return env

    def _pump(self, proc: subprocess.Popen) -> None:
        for raw in proc.stdout:
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            print(line, flush=True)
            if line.startswith(SUMMARY_PREFIX):
                self.summary = line

    @staticmethod
    def _stop(proc: subprocess.Popen, job) -> None:
        """End the run: on Windows its job, every process at once and with no grace;
        elsewhere SIGINT to its process group, then SIGKILL `KILL_GRACE_S` later."""
        if job is not None:
            try:
                job.terminate()
            except OSError:
                proc.kill()
            proc.wait()
            return
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGINT)
        try:
            proc.wait(timeout=KILL_GRACE_S)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()

    # step 5
    def take(self) -> None:
        settings = self.settings
        if not settings.takes:
            return
        env = {key: value for key, value in os.environ.items()
               if key not in (TIMED_LOCK_FD_ENV, TIMED_LOCK_TOKEN_ENV)}
        failed = False
        for name, results_dir in settings.takes.items():
            cmd = [settings.uv, "run", "--locked", "--python", settings.python, "moxi-dev",
                   "timed", "take", str(results_dir / name), "--machine", name]
            if settings.record_dir is not None:
                cmd += ["--record-dir", str(settings.record_dir)]
            try:
                proc = subprocess.run(cmd, cwd=settings.tree, env=env, check=False,
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      **_NO_WINDOW)
            except OSError as exc:
                code, why = None, f"{name}: {exc}"
            else:
                code, why = proc.returncode, f"{name}: exit {proc.returncode}"
                for line in proc.stdout.decode("utf-8", "replace").splitlines():
                    print(line, flush=True)
            if code != 0:
                self.fail("take", why)
                failed = True
        if not failed:
            self.steps["take"] = "ok"

    # step 6
    def record_dir(self) -> Path | None:
        if self.settings.record_dir is not None:
            return self.settings.record_dir
        return self.common_dir / "moxi-dev" / "timed" if self.common_dir else None

    def finish(self) -> int:
        if self.needs_person:
            code = 2
        elif self.not_settled is not None:
            code = 0
        elif self.cut:
            code = 1
        elif self.run_exit == 3:
            code = 0
        else:
            code = 2 if self.run_exit is None else self.run_exit
        if not self.by_hand:
            try:
                self.write_tick_file(code)
            except (TickError, OSError) as exc:
                _say(self.machine, f"tick file failed: {exc}")
                code = 2
        _say(self.machine, f"exit {code}")
        return code

    def write_tick_file(self, code: int) -> Path:
        record_dir = self.record_dir()
        if record_dir is None:
            raise TickError("no record directory: schedule.json names none and the "
                            "clone's git directory wasn't read")
        ticks = record_dir / self.machine / "ticks"
        ticks.mkdir(parents=True, exist_ok=True)
        where = ticks / f"{self.started:%Y%m%dT%H%M%SZ}.json"  # noqa: MX7 -- a tick record's file name
        data = {"format": TICK_FORMAT, "machine": self.machine,
                "started": _iso(self.started), "tick_version": TICK_VERSION,
                "commit": self.commit, "steps": self.steps, "failure": self.failure,
                "not_settled": self.not_settled, "summary": self.summary,
                "run_exit": self.run_exit, "not_measured": not_measured(self.summary),
                "exit": code,
                "invocation": None if WINDOWS else os.environ.get("INVOCATION_ID")}
        part = ticks / f"{where.name}.{os.getpid()}.part"
        try:
            part.write_text(json.dumps(data, indent=1), encoding="utf-8")
            _replace(part, where)
        finally:
            part.unlink(missing_ok=True)
        return where


def _lock_with_token(fd: int) -> str:
    """Lock byte 0 of the run lock open on `fd` without waiting (`msvcrt`), then write the
    holder line at offset 1, a fresh token and a line break; the token. TickError when the
    lock is held."""
    os.lseek(fd, 0, os.SEEK_SET)
    try:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    except OSError:
        raise TickError("another timed run is measuring in this clone") from None
    if hasattr(msvcrt, "setmode"):
        msvcrt.setmode(fd, getattr(os, "O_BINARY", 0))
    token = secrets.token_hex(16)
    line = f"{token}\n".encode("ascii")
    os.lseek(fd, 1, os.SEEK_SET)
    os.write(fd, line)
    os.ftruncate(fd, 1 + len(line))
    return token


def _load_win(run_dir: Path):
    """The core's Job Objects, from the copy of `_win.py` that `schedule` put in the run
    directory as `tick_win.py`, loaded by path (`-I` leaves the run directory off
    `sys.path`). TickError when it can't be loaded."""
    path = run_dir / TICK_WIN
    try:
        spec = importlib.util.spec_from_file_location("tick_win", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except (OSError, ImportError, SyntaxError) as exc:
        raise TickError(f"{TICK_WIN}: {exc}; run schedule again") from exc
    return module


class _Log:
    """`tick.log`: every line a tick with no console prints, appended, and rolled to
    `tick.log.1` once it passes `TICK_LOG_ROLL_MIB`."""

    def __init__(self, path: Path) -> None:
        self.path, self.fh = path, None

    def write(self, text: str) -> int:
        if self.fh is None:
            self.fh = open(self.path, "ab")   # held across writes; close() closes it
        self.fh.write(text.encode("utf-8", "replace"))
        if text.endswith("\n") and self.fh.tell() > TICK_LOG_ROLL_MIB * 1024 * 1024:
            self.close()
            with contextlib.suppress(OSError):
                _replace(self.path, self.path.with_name(f"{TICK_LOG}.1"))
        return len(text)

    def flush(self) -> None:
        if self.fh is not None:
            self.fh.flush()

    def close(self) -> None:
        fh, self.fh = self.fh, None
        if fh is not None:
            fh.close()


# --- the command line ------------------------------------------------------------------

def _say(machine: str, text: str) -> None:
    print(f"moxi-dev timed tick: {machine}: {text}", flush=True)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tick.py",
        description="The timed tests' scheduled tick, run from a machine's run directory.")
    parser.add_argument("--stamp-only", action="store_true",
                        help="write the source's stamp when it doesn't name main's commit, "
                             "and nothing else")
    parser.add_argument("--hand", action="store_true",
                        help="a hand tick: lock, tree and a run that isn't --scheduled; "
                             "no tick file")
    parser.add_argument("--slack", type=float, metavar="F",
                        help="the hand tick's slack factor (default: the machine's)")
    return parser


def main(argv: list[str] | None = None, *, run_dir: Path | None = None) -> int:
    """A tick, from the run directory (this file's own, or `run_dir`).

    With no console (`sys.stdout` None, as under `pythonw` on Windows) every line the
    tick prints, its own and the run's, goes to `tick.log` in the run directory instead.

    In order; each step that fails prints `moxi-dev timed tick: <machine>: <step> failed:
    <reason>` and the tick goes to step 6:

    1. Lock: the run lock (a clone's `<git common dir>/moxi-dev/timed/.run-lock`, or the
       run tree's own `.moxi-dev/timed/.run-lock`), taken without waiting on a descriptor
       the run inherits. On Windows, where a lock can't be handed to a child, the tick
       locks byte 0 (`msvcrt`) and holds it to its end, and writes a holder line at
       offset 1, a fresh 32-hex-character token, which the run proves its lock by.
    2. Stamp, when `schedule.json` says this machine writes it: the stamp writer.
    3. Tree: on a clone, `git checkout --quiet --force --detach main` in the run tree; on
       a synced source, the verified copy. A copy that doesn't verify ends the tick `not
       measured: tree not settled: <cause>`, which is no failure.
    4. Run: `<uv> run --locked --python <python> moxi-dev timed --scheduled --machine
       <name>`, `<python>` being `schedule.json`'s, with `--record-dir` and `--idle-line`
       as set, and `MOXI_TEST_TIMED_LOCK_FD` (on Windows `MOXI_TEST_TIMED_LOCK_TOKEN`)
       and `MOXI_TEST_TIMED_SLACK` set for it alone; its output goes to this tick's, each
       line ending at its `\\n` or `\\r\\n`, neither kept (so on Windows the summary holds
       no `\\r`). Bound at 35 minutes: SIGINT to its process group, SIGKILL 30 s later.
       A run that exits 1 or 2 (or outside 0-3, read as 2) fails. On Windows the tick
       first loads `tick_win.py` and refuses to run below the normal priority class
       (`run failed: below normal priority`, a person must act); then it starts the run
       suspended inside a kill-on-close Job Object of its own and resumes it there
       (`Job.start`), so every process of the run is in the job, and at the bound it ends
       the job, every process at once, with no grace. A run that can't be started (`run
       failed: could not start`) leaves none behind.
    5. Take, whatever the run did: `<uv> run --locked --python <python> moxi-dev timed
       take DIR/NAME --machine NAME` for each take, in the run tree, on the run's `.venv`.
    6. The tick file, `<record dir>/<machine>/ticks/YYYYMMDDTHHMMSSZ.json` (part file,
       then rename): `format`, `machine`, `started`, `tick_version`, `commit` (or null),
       `steps` (each of lock, stamp, tree, run, take: ok, failed, skipped, or `not
       settled` for the tree), `failure` (the first failure line), `not_settled` (the
       cause), `summary` (the run's summary line), `run_exit` (the run's exit, or null),
       `not_measured` (the summary's count, or null), `exit`, `invocation` (systemd's
       `INVOCATION_ID`; null on Windows). Then the exit: 2 when the lock, the stamp, the
       checkout, the copy or a take failed, or the run was below normal priority; 0 for
       a tree not settled or a run that exited 3, neither a failed run (the tick file
       keeps the cause); 1 for a run cut at its bound; else the run's.

    `--hand` runs steps 1, 3 and 4 with a run that isn't `--scheduled`, at `--slack` (the
    machine's factor by default), and writes no tick file. `--stamp-only` writes the
    stamp and nothing else.
    """
    run_dir = run_dir or Path(__file__).resolve().parent
    if sys.stdout is not None:
        return _main(argv, run_dir)
    log = _Log(run_dir / TICK_LOG)
    held = sys.stdout, sys.stderr
    sys.stdout = sys.stderr = log
    try:
        return _main(argv, run_dir)
    except Exception:
        traceback.print_exc(file=log)
        raise
    finally:
        sys.stdout, sys.stderr = held
        log.close()


def _main(argv: list[str] | None, run_dir: Path) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.slack is not None and not args.hand:
        parser.error("--slack goes with --hand")
    if args.stamp_only and args.hand:
        parser.error("--stamp-only and --hand are two ticks")
    try:
        settings = read_settings(run_dir)
    except ValueError as exc:
        print(f"moxi-dev timed tick: {exc}; run schedule again", flush=True)
        return 2
    if args.stamp_only:
        if not settings.git:
            _say(settings.machine, "stamp failed: the source has no git")
            return 2
        try:
            commit, wrote = write_stamp(settings.git, settings.source)
        except (TickError, OSError) as exc:
            _say(settings.machine, f"stamp failed: {exc}")
            return 2
        _say(settings.machine, f"stamp {'written' if wrote else 'kept'} for {commit[:12]}")
        return 0
    slack = settings.slack if args.slack is None else args.slack
    if not (math.isfinite(slack) and slack >= 1):
        _say(settings.machine, f"--slack is a finite number of at least 1; it is {slack!r}")
        return 2
    return Tick(settings, by_hand=args.hand, slack=slack).go()


if __name__ == "__main__":
    sys.exit(main())
