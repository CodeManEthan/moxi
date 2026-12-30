"""Memory snapshots: a named, read-only copy of what recall reads, as it stood just before
a moment.

A snapshot lives in the `snapshots` folder of memory's data directory, in a folder named
by a random 12-hex id that carries no meaning, so a path an agent sees doesn't name the
test. Its name (`[a-z0-9-]`, at most `NAME_MAX_CHARS`, chosen by whoever cuts it) is kept
in its manifest. The folder holds:

- `snapshot.toml`, the manifest: the name, the moment, the parameters of the cut, the
  counts of what was kept and left out with why, the notes folders it froze with their
  commits, the memory schema it was cut under and the versions of the packages that cut
  it. It holds names, ids, paths, hashes, counts and times, never a record's text;
- `excluded.jsonl`, one line per session or notes file left out, with why;
- `sessions.jsonl`, the cut list: sessions' list of the transcript files as they stood
  at the moment, each with the byte it is read to (`moxi_sessions.api.make_cut_list`).
  A snapshot of format 1 holds it as `cut-list.jsonl` (`OLD_CUT_LIST`), and
  `cut_list_file` finds it under either name;
- `cache/memory/index/`, the trimmed copy of the index, laid out as memory's cache
  directory lays out the live one (`moxi_memory.snapshot_index`);
- `state-template/`, memory's state as it stood at the moment: the session table with
  only the sessions the trimmed index holds, the queues emptied, and the lines of the
  earlier recalls' log dated before the moment; each run of a seat copies it;
- `config/`, copies of memory's, sessions' and notes' config files with the keys a
  snapshot sets (`CONFIG_KEYS`) replaced, the lists that name the hand tests
  (`CONFIG_LEFT_OUT`) taken out and no comments;
- `notes/`, each notes folder as it stood at the moment, the notes root in `notes/root/`
  and each other folder named in `notes/<n>/` (`moxi_notes.api.tree_at`);
- `repos/`, each repo named at the cut, cloned through git and cut to its last commit
  before the moment, one work tree in `repos/<n>/` (`moxi_memory.snapshot_repo`);
- `runs/`, the only folder left writable, for the runs that use the snapshot.

`runs.jsonl` beside the snapshots is the ledger of the sessions that ran in a snapshot
seat. Every cut leaves those sessions out.

**Cutting one (`add`).** Every step runs in one process and writes only inside a part
folder, `.<id>.part/` in the snapshots folder, which is renamed into place at the end,
under the snapshots lock and only while the name is still free. The cut holds the lock
file `.<id>.part.lock` beside its part folder from its first write to its last. A cut
that fails removes its part folder; one that is killed leaves it, and a later cut removes
each part folder whose lock no cut holds. The cut runs no ingest and writes nothing in
the live index, state, notes or config: it reads the live index and state store through
SQLite's online backup over read-only connections, sessions writes the cut list into the
part folder, and notes writes its export there. Before anything is copied, the live index
must have read everything dated before the moment (`snapshot_index.check_caught_up`).

The steps, in order: the checks, with the markers read and, given a prompt file, the
review's look at the live index (`snapshot_review.prepare`), and the repo checks
(`snapshot_repo.prepare`), which write nothing; the index copy; the state copy; the notes;
the repo clones (`snapshot_repo.write`); the settling (`snapshot_review.settle`): the
marker hits in the index copy and, when asked, the transcripts, the marked notes files
dropped, the review's look at the frozen notes, and a refusal while any hit or listed
record is unsettled; the cut
list, with each session cut at a marker cut at its own moment; the index trims, which
read the cut list; the state template, from the trimmed index; the index's records; the
config copies; the manifest and `excluded.jsonl`; the purge of the index copy and the
state template; their seal; the files made read-only; and the rename.

**Cutting one again (`ask_like`).** `add NEW --like NAME` cuts at NAME's moment with the
parameters its manifest recorded: its exclusions, its notes folders, its repos, its marker
files, its prompt file and how each record was settled, not the lists config names today. A cut
records its prompt and marker files as absolute paths; a recut warns of each whose SHA-256
is not the one recorded. It gives the same snapshot while the sources still exist.
`--replace` lets a cut take the name of a snapshot that exists: the new one is cut whole
first, and the old one goes only at the rename, under the snapshots lock, while
no run of it holds its lock.

**Keeping them (`listed`, `find`, `remove`).** Each snapshot is read from its manifest:
whether installed memory can read it (`OLD_SCHEMA` when it was cut under an index schema
it can't), its runs and how many of them still hold their run lock, and how many of its
cut list's entries no longer check out (sessions' `check_cut_list`), so a snapshot losing
sessions to the harness's cleanup shows before a run. `remove` takes away the snapshot's
own folder, its runs included, and keeps the runs ledger. It refuses while a run's lock is
held, unless forced; a lock it can't read counts as held. A run's lock is held by the
process that made the run, from `make_snapshot_run` until it releases the run or exits;
a free lock means no such process is left. Windows renames no folder a process has a file
open in, so there a run's held lock keeps the snapshot even from a forced remove. A folder
the system won't let go ends a remove or a cut as `Refused`, with the snapshot as it was.

A cut's locks go through `moxi.files`, and its lock file goes after its lock is let go,
since Windows removes no file a process has open.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import stat
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from . import settings

#: The folder in memory's data directory that holds the snapshots and the runs ledger.
SNAPSHOTS_DIR = "snapshots"
#: The ledger of the sessions that ran in a snapshot seat, beside the snapshots.
RUNS_LEDGER = "runs.jsonl"
#: The lock every cut holds while it renames its part folder into place.
SNAPSHOTS_LOCK = "snapshots.lock"
#: A snapshot's own files and folders.
MANIFEST = "snapshot.toml"
EXCLUDED = "excluded.jsonl"
#: The cut list's file. Its name says only what it lists, since a sandboxed seat's agent
#: is shown it.
CUT_LIST = "sessions.jsonl"
#: The cut list's file in a snapshot of format 1.
OLD_CUT_LIST = "cut-list.jsonl"
CACHE_DIR = "cache"
STATE_TEMPLATE_DIR = "state-template"
CONFIG_DIR = "config"
NOTES_DIR = "notes"
RUNS_DIR = "runs"
#: The folder of the notes root's frozen copy, under `NOTES_DIR`.
NOTES_ROOT_DIR = "root"
#: The manifest's format version: 2 names the cut list `CUT_LIST`, 1 `OLD_CUT_LIST`.
FORMAT = 2
#: The longest name a snapshot may take.
NAME_MAX_CHARS = 40
#: The sessions interface the cut speaks: the cut list and the marker sweep.
SESSIONS_INTERFACE = 12
#: The notes interface the cut speaks: a notes folder as it stood at a moment.
NOTES_INTERFACE = 3
#: The tables of the state template that start empty.
EMPTIED_TABLES = ("prompt_notes", "rebuild", "removal", "request", "unfinished", "waiting")
#: The packages whose versions the manifest records.
PACKAGES = ("moxi", "moxi-memory", "moxi-notes", "moxi-sessions")
#: How `listed` marks a snapshot cut under an index schema installed memory can't read.
OLD_SCHEMA = "old-schema"
#: How `listed` marks a snapshot whose manifest a newer memory wrote.
NEWER_FORMAT = "newer-format"
#: The sessions interface the decay count speaks: how a cut list's entries check out.
DECAY_SESSIONS_INTERFACE = 17

_NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
_ID = re.compile(r"[0-9a-f]{12}")
_PART = re.compile(r"\.([0-9a-f]{12})\.part")


class Refused(Exception):
    """A cut that can't run as asked: what stops it, with the fix when there is one, and
    any lines to show under it."""

    def __init__(self, what: str, fix: str = "", lines: Sequence[str] = ()):
        super().__init__(what)
        self.what = what
        self.fix = fix
        self.lines = tuple(lines)


@dataclass(frozen=True, kw_only=True)
class Ask:
    """What a cut is asked for. `at` is the moment, in seconds since the epoch; the
    paths are as given. `replace` lets the cut take the name of a snapshot that exists.
    `like` names the snapshot the cut repeats (`ask_like`): the lists then hold the notes
    globs, notes folders, repos and marker files it recorded, config's are not joined in again,
    and each file it read is checked against the SHA-256 it recorded."""

    name: str
    at: float
    exclude_notes: tuple[str, ...] = ()
    exclude_sessions: tuple[str, ...] = ()
    notes_dirs: tuple[str, ...] = ()
    repo_dirs: tuple[str, ...] = ()
    prompt_file: str | None = None
    markers: tuple[str, ...] = ()
    keep_sessions: tuple[str, ...] = ()
    cut_sessions: tuple[str, ...] = ()
    keep_notes: tuple[str, ...] = ()
    sweep_transcripts: bool = False
    replace: bool = False
    like: str | None = None


@dataclass(frozen=True)
class Added:
    """A snapshot `add` cut: its name, id, folder and moment, the lines that say what
    it holds, and the id of the snapshot it replaced, if any."""

    name: str
    snapshot_id: str
    path: Path
    at: float
    lines: tuple[str, ...] = ()
    replaced: str | None = None


@dataclass(frozen=True)
class Kept:
    """One snapshot as `listed` and `find` read it.

    * `name`, `snapshot_id`, `path`, `at`, `cut_at`, `schema`: from its manifest.
    * `marks`: `OLD_SCHEMA` or `NEWER_FORMAT` when installed memory can't read it.
    * `runs`: its run folders; `running`: those whose lock is held, or can't be read.
    * `decay`: sessions' `CutListCheck` of its cut list, or None with `decay_why`.
    * `manifest`: the manifest as read.
    """

    name: str
    snapshot_id: str
    path: Path
    at: float
    cut_at: float | None
    schema: Any
    marks: tuple[str, ...]
    runs: tuple[str, ...]
    running: tuple[str, ...]
    decay: Any = None
    decay_why: str | None = None
    manifest: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Removed:
    """A snapshot `remove` took away: its name, id and folder, its runs, those whose lock
    was held when forced, and the part folder that holds what the system didn't let go,
    if any, which a later cut removes."""

    name: str
    snapshot_id: str
    path: Path
    runs: tuple[str, ...]
    forced: tuple[str, ...] = ()
    left: Path | None = None


@dataclass
class _Cut:
    """What the steps of one cut found, for the manifest and the lines."""

    ask: Ask
    snapshot_id: str
    part: Path
    final: Path
    env: Mapping[str, str] | None
    excluded: list[dict[str, Any]] = field(default_factory=list)
    manifest: dict[str, Any] = field(default_factory=dict)
    lines: list[str] = field(default_factory=list)


# -- places ----------------------------------------------------------------------------

def snapshots_dir(env: Mapping[str, str] | None = None) -> Path:
    """The folder that holds the snapshots and the runs ledger."""
    return settings.data_dir(env) / SNAPSHOTS_DIR


def ledger_path(env: Mapping[str, str] | None = None) -> Path:
    """The runs ledger."""
    return snapshots_dir(env) / RUNS_LEDGER


def cut_list_file(snapshot_dir: Path) -> Path:
    """The snapshot's cut list: `CUT_LIST` when that file is there, else `OLD_CUT_LIST`
    (format 1) when that one is, else `CUT_LIST`, so an error about a missing list names
    the file a snapshot holds now."""
    snapshot_dir = Path(snapshot_dir)
    new = snapshot_dir / CUT_LIST
    if os.path.lexists(new):
        return new
    old = snapshot_dir / OLD_CUT_LIST
    return old if os.path.lexists(old) else new


# -- names -----------------------------------------------------------------------------

def check_name(name: str) -> None:
    """Raise `Refused` unless `name` is a snapshot name: lower-case letters, digits and
    `-`, starting with a letter or digit, at most `NAME_MAX_CHARS` long."""
    if not isinstance(name, str) or not _NAME.fullmatch(name) or len(name) > NAME_MAX_CHARS:
        raise Refused(f"{name!r} is not a snapshot name",
                      f"use lower-case letters, digits and -, at most {NAME_MAX_CHARS} "
                      "characters, such as p5")


def names(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Each snapshot's name and the id of its folder. A folder whose manifest can't be
    read is left out."""
    import tomllib

    out: dict[str, str] = {}
    try:
        found = sorted(os.listdir(snapshots_dir(env)))
    except OSError:
        return out
    for snapshot_id in found:
        if not _ID.fullmatch(snapshot_id):
            continue
        try:
            with open(snapshots_dir(env) / snapshot_id / MANIFEST, "rb") as fh:
                name = tomllib.load(fh).get("name")
        except (OSError, ValueError):
            continue
        if isinstance(name, str):
            out[name] = snapshot_id
    return out


def ledger_sessions(env: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """Every session the runs ledger names: each line's `session`. A line that doesn't
    read as one is skipped."""
    return sessions_in_ledger(ledger_path(env))


def sessions_in_ledger(ledger: Path) -> tuple[str, ...]:
    """Every session the runs ledger at `ledger` names, as `ledger_sessions` reads them."""
    try:
        text = ledger.read_text(encoding="utf-8")
    except (FileNotFoundError, NotADirectoryError):
        return ()
    out: dict[str, None] = {}
    for raw in text.splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if isinstance(line, dict) and isinstance(line.get("session"), str) and line["session"]:
            out[line["session"]] = None
    return tuple(out)


# -- the cut ---------------------------------------------------------------------------

def add(ask: Ask, *, env: Mapping[str, str] | None = None,
        say: Callable[[str], None] | None = None) -> Added:
    """Cut the snapshot `ask` names. Raises `Refused`, having written nothing that stays,
    when it can't be cut as asked."""
    check_name(ask.name)
    ask = _absolute(ask)
    config = settings.read(env)
    recorded = _manifest(ask.like, env)[1] if ask.like is not None else None
    old_id = names(env).get(ask.name)
    if old_id is not None:
        if not ask.replace:
            raise Refused(f"a snapshot named {ask.name} exists",
                          "choose another name, or replace it with --replace")
        _refuse_running(ask.name, snapshots_dir(env) / old_id, force=False)
    if recorded is not None:
        config = _Recorded(config)
    notes_dirs = _notes_dirs(ask, config)
    exclude_notes = tuple(dict.fromkeys((*config["snapshot.exclude_notes"],
                                         *ask.exclude_notes)))
    from . import snapshot_index, snapshot_repo, snapshot_review

    review = snapshot_review.prepare(ask, config, env=env)
    changed = _changed_since(ask, recorded, review) if recorded is not None else []
    snapshot_index.check_caught_up(ask.at, env=env)
    repo_plans = snapshot_repo.prepare(ask, config, env=env, notes_dirs=notes_dirs,
                                       exclude=exclude_notes, markers=review.markers)
    with _cutting(env) as (snapshot_id, part):
        cut = _Cut(ask, snapshot_id, part, snapshots_dir(env) / snapshot_id, env)
        cut.lines.extend(changed)
        _note(say, f"cutting {ask.name} into {part}")
        db = snapshot_index.copy_index(part, env=env)
        template = part / STATE_TEMPLATE_DIR / _state_name()
        copy_state(template, env=env)
        runs = ledger_sessions(env)
        held = _notes(cut, notes_dirs, exclude_notes)
        snapshot_repo.write(cut, repo_plans)
        if recorded is not None:
            cut.lines[len(changed):len(changed)] = _commits_since(ask, recorded,
                                                                  cut.manifest)
        settled = snapshot_review.settle(
            review, ask, db=db, runs=runs, config=config, say=say,
            copies=snapshot_review.notes_copies(part, cut.manifest["notes"]))
        _settled(cut, settled)
        _cut_list(cut, exclude_sessions=(*ask.exclude_sessions, *runs),
                  session_cuts=settled.session_cuts)
        trimmed = snapshot_index.trim(db, at=ask.at, cut_list=part / CUT_LIST,
                                      session_cuts=settled.session_cuts,
                                      exclude_sessions=ask.exclude_sessions, runs=runs)
        _index(cut, trimmed)
        make_state_template(part / STATE_TEMPLATE_DIR, at=ask.at, kept=trimmed.kept,
                            session_cuts=settled.session_cuts,
                            left_out=(*ask.exclude_sessions, *runs,
                                      *(s for _, s in trimmed.left_out)),
                            env=env)
        snapshot_index.write_records(db, at=ask.at, name=ask.name, cut_list=part / CUT_LIST)
        write_config_copies(part / CONFIG_DIR, final=cut.final, env=env,
                            notes_root=held)
        (part / RUNS_DIR).mkdir(mode=0o700)
        _write_own_files(cut, exclude_notes=exclude_notes)
        snapshot_index.purge(db, fts=snapshot_index.FTS_TABLES)
        snapshot_index.purge(template)
        snapshot_index.seal(db)
        snapshot_index.seal(template)
        freeze(part, writable=(part / RUNS_DIR,))
        replaced = _rename(cut)
    return Added(ask.name, snapshot_id, cut.final, ask.at, tuple(cut.lines), replaced)


def _note(say, line: str) -> None:
    if say is not None:
        say(line)


def _absolute(ask: Ask) -> Ask:
    """`ask` with its prompt file and marker files as absolute paths, so the manifest
    names the files read whatever folder a later `--like` runs from."""
    def absolute(text: str) -> str:
        return os.path.abspath(os.path.expanduser(text))

    return replace(ask, prompt_file=absolute(ask.prompt_file) if ask.prompt_file else None,
                   markers=tuple(dict.fromkeys(absolute(m) for m in ask.markers)))


class _Recorded(Mapping):
    """Memory's settings for a cut made `--like` another: the notes globs, notes folders,
    repos and marker files config names today are left out, since the cut's own lists hold
    the ones the first cut recorded."""

    _LISTS = frozenset({"snapshot.exclude_notes", "snapshot.marker_files",
                        "snapshot.notes_dirs", "snapshot.repo_dirs"})

    def __init__(self, config):
        self._config = config

    def __getitem__(self, key: str) -> Any:
        return () if key in self._LISTS else self._config[key]

    def __iter__(self):
        return iter(self._config)

    def __len__(self) -> int:
        return len(self._config)


def _changed_since(ask: Ask, recorded: Mapping[str, Any], review) -> list[str]:
    """A warning line for each file the first cut read, `ask.like`, that reads differently
    now: a marker file or the prompt file whose SHA-256 is not the one it recorded."""
    out = []
    markers = recorded.get("markers") if isinstance(recorded.get("markers"), Mapping) else {}
    now = {f["path"]: f["sha256"] for f in review.markers.files}
    for item in markers.get("files") or ():
        if not isinstance(item, Mapping) or not isinstance(item.get("path"), str):
            continue
        path = os.path.abspath(os.path.expanduser(item["path"]))
        if path in now and now[path] != item.get("sha256"):
            out.append(f"warning: the marker file {path} has changed since {ask.like} was "
                       "cut; this cut reads its lines as they are now")
    params = recorded.get("params") if isinstance(recorded.get("params"), Mapping) else {}
    first = params.get("prompt_file")
    looked = recorded.get("review") if isinstance(recorded.get("review"), Mapping) else {}
    if (isinstance(first, str) and review.prompt is not None
            and os.path.abspath(os.path.expanduser(first)) == ask.prompt_file
            and review.prompt.sha256 != looked.get("prompt_sha256")):
        out.append(f"warning: the prompt file {ask.prompt_file} has changed since "
                   f"{ask.like} was cut; this cut reviews it as it is now")
    return out


def _commits_since(ask: Ask, recorded: Mapping[str, Any],
                   manifest: Mapping[str, Any]) -> list[str]:
    """A warning line for each notes folder and repo the first cut, `ask.like`, recorded
    a commit for, that this cut takes from another commit for the same moment, as when
    its history was rewritten beneath the moment; and for each such notes folder that is
    in no git work tree now. A folder the first cut didn't hold, or held with no commit,
    gives none."""
    out = []
    for part, what, takes in (("notes", "notes folder", "copies"), ("repos", "repo", "clones")):
        then = {live: commit for live, commit in _commits(recorded, part).items() if commit}
        for live, commit in _commits(manifest, part).items():
            first = then.get(live)
            if first is None or commit == first:
                continue
            if commit is None:
                out.append(f"warning: the {what} {live} was read from commit {first[:12]} "
                           f"when {ask.like} was cut and is in no git work tree now; this "
                           f"cut {takes} its files by their times")
            else:
                out.append(f"warning: the {what} {live} gives commit {commit[:12]} for the "
                           f"moment, not {first[:12]} as when {ask.like} was cut; this cut "
                           f"{takes} {commit[:12]}")
    return out


def _commits(manifest: Mapping[str, Any], part: str) -> dict[str, str | None]:
    """Each folder of the manifest's `part`, `notes` or `repos`, by its live path, to the
    commit it was taken from, None for one taken from no commit."""
    held = manifest.get(part)
    entries = held.get("folders") if isinstance(held, Mapping) else None
    out: dict[str, str | None] = {}
    for item in entries if isinstance(entries, list) else ():
        if isinstance(item, Mapping) and isinstance(item.get("live"), str):
            commit = item.get("commit")
            out[item["live"]] = commit if isinstance(commit, str) and commit else None
    return out


def _notes_dirs(ask: Ask, config) -> tuple[Path, ...]:
    out: dict[Path, None] = {}
    for text in (*config["snapshot.notes_dirs"], *ask.notes_dirs):
        path = Path(os.path.expanduser(text))
        if not path.is_absolute():
            raise Refused(f"--notes-dir {text} is not an absolute folder",
                          "give the notes folder as an absolute path")
        if not path.is_dir():
            raise Refused(f"there is no notes folder at {path}",
                          "name a folder that exists, or take it off snapshot.notes_dirs")
        out[path] = None
    return tuple(out)


@contextmanager
def _cutting(env):
    """Make a part folder under a new id, holding its lock, and yield `(id, part)`. The
    part folder is removed when the block raises, or left for a later cut where the system
    doesn't let it go; its lock file is removed when the block ends."""
    from moxi import files

    snaps = snapshots_dir(env)
    files.private_dir(snaps)
    remove_stale_parts(env)
    snapshot_id = secrets.token_hex(6)
    lock = snaps / f".{snapshot_id}.part.lock"
    try:
        with files.lock(lock, timeout_s=0):
            part = snaps / f".{snapshot_id}.part"
            part.mkdir(mode=0o700)
            try:
                yield snapshot_id, part
            except BaseException:
                try:
                    remove_tree(part)
                except OSError:
                    pass                    # a later cut removes the part folder left
                raise
    finally:
        _remove_lock(lock)


@contextmanager
def _aside_lock(lock: Path):
    """Hold the lock file of a snapshot's part folder, and remove it once let go. One
    another process holds raises `files.LockTimeout` and stays."""
    from moxi import files

    taken = False
    try:
        with files.lock(lock, timeout_s=0):
            taken = True
            yield
    finally:
        if taken:
            _remove_lock(lock)


def _remove_lock(lock: Path) -> None:
    """Remove a part's lock file, its lock already let go: Windows removes no file a
    process has open. One another process has open there at that moment is left for a
    later cut's `remove_stale_parts`."""
    try:
        lock.unlink(missing_ok=True)
    except PermissionError:
        if os.name != "nt":
            raise


def remove_stale_parts(env: Mapping[str, str] | None = None) -> list[str]:
    """Remove each part folder, and each lone part lock file, whose lock no cut holds.
    One the system doesn't let go is left for a later cut. Returns the ids removed."""
    from moxi import files

    snaps = snapshots_dir(env)
    try:
        found = os.listdir(snaps)
    except OSError:
        return []
    ids = {m.group(1) for name in found
           if (m := _PART.fullmatch(name.removesuffix(".lock")))}
    removed = []
    for snapshot_id in sorted(ids):
        lock = snaps / f".{snapshot_id}.part.lock"
        try:
            with files.lock(lock, timeout_s=0):
                remove_tree(snaps / f".{snapshot_id}.part")
        except (files.LockTimeout, RuntimeError, OSError):
            continue
        _remove_lock(lock)
        removed.append(snapshot_id)
    return removed


def remove_tree(path: Path) -> None:
    """Remove the folder `path` and all it holds, read-only parts included. A missing
    folder is no error."""
    def again(func, target, _exc):
        parent = os.path.dirname(target)
        for each in (parent, target):
            try:
                os.chmod(each, stat.S_IRWXU)
            except OSError:
                pass
        func(target)

    if os.path.lexists(path):
        shutil.rmtree(path, onexc=again)


def _state_name() -> str:
    from .state import STATE_DB

    return STATE_DB


def copy_state(dest: Path, *, env: Mapping[str, str] | None = None) -> None:
    """Copy memory's live state store to `dest` with SQLite's online backup, read through
    a read-only connection, so the live store is never written. With no live store yet,
    `dest` is a new store at the current schema."""
    from moxi import store

    from . import state

    live = state.path(env)
    dest_conn = store.connect(dest, create=True)
    try:
        if live.is_file():
            live_conn = store.connect_read_only(live)
            try:
                live_conn.backup(dest_conn)
            finally:
                live_conn.close()
        store.migrate(dest_conn, state.SCHEMA)
    finally:
        dest_conn.close()


def make_state_template(template_dir: Path, *, at: float,
                        kept: Mapping[tuple[str, str], float],
                        session_cuts: Mapping[str, float] | None = None,
                        left_out: Iterable[str] = (),
                        env: Mapping[str, str] | None = None) -> None:
    """Make the state template in `template_dir` from the state copy already there: the
    session table keeps only the sessions `kept` names (`(harness, session id)` to the
    time of the last row the trimmed index keeps for it), each with `newest` set to that
    time and `written` to no later than `at`; the tables in `EMPTIED_TABLES` are emptied;
    and the lines of the earlier recalls' log dated before `at`, or before the earlier
    moment `session_cuts` gives the log's session, are copied from the live state, but
    for the sessions `left_out` names. A line with no time is left out."""
    from moxi import store

    from . import state

    conn = store.connect(template_dir / state.STATE_DB, create=False)
    try:
        with store.transaction(conn):
            for table in EMPTIED_TABLES:
                conn.execute(f"DELETE FROM {table}")
            held = conn.execute("SELECT harness, session_id FROM sessions").fetchall()
            for harness, session_id in held:
                newest = kept.get((harness, session_id))
                if newest is None:
                    conn.execute("DELETE FROM sessions WHERE harness = ? AND session_id = ?",
                                 (harness, session_id))
                else:
                    conn.execute("UPDATE sessions SET newest = ?, written = min(written, ?) "
                                 "WHERE harness = ? AND session_id = ?",
                                 (newest, at, harness, session_id))
    finally:
        conn.close()
    _copy_recall_log(template_dir, at=at, cuts=session_cuts or {}, left_out=set(left_out),
                     env=env)


def _copy_recall_log(template_dir: Path, *, at: float, cuts: Mapping[str, float],
                     left_out: set[str], env) -> None:
    from moxi import files

    from . import recalls

    live = settings.state_dir(env) / recalls.DIR_NAME / recalls.LOG
    try:
        found = sorted(p for p in live.glob("*.jsonl") if recalls.is_safe(p.stem))
    except OSError:
        return
    for path in found:
        if path.stem in left_out:
            continue
        moment = min(at, cuts.get(path.stem, at))
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        kept = [raw for raw in text.splitlines() if _dated_before(raw, moment)]
        if kept:
            files.atomic_write(template_dir / recalls.DIR_NAME / recalls.LOG / path.name,
                               "\n".join(kept) + "\n", mode=0o600)


def _dated_before(raw: str, at: float) -> bool:
    try:
        line = json.loads(raw)
    except ValueError:
        return False
    when = line.get("at") if isinstance(line, dict) else None
    return isinstance(when, int | float) and not isinstance(when, bool) and when < at


def _index(cut: _Cut, trimmed) -> None:
    """The index trims' counts for the manifest, each session they left out whole for
    `excluded.jsonl` (but those begun at or after the moment), and the line."""
    from . import snapshot_index

    cut.manifest["index"] = trimmed.manifest()
    for session in cut.ask.exclude_sessions:
        cut.excluded.append({"session": session, "why": "excluded"})
    for (harness, session), why in sorted(trimmed.left_out.items()):
        if why not in ("excluded", snapshot_index.NOT_LISTED):
            cut.excluded.append({"harness": harness, "session": session, "why": why})
    cut.lines.append(f"index: {trimmed.rows} rows and {trimmed.tails} tool-result tails "
                     f"of {len(trimmed.kept)} sessions kept; "
                     f"{trimmed.rows_by_time + trimmed.tails_by_time} dated at or after "
                     f"the moment and {trimmed.rows_past_cut + trimmed.tails_past_cut} "
                     f"past a transcript's cut taken out; {len(trimmed.left_out)} "
                     "sessions left out whole")


def _settled(cut: _Cut, settled) -> None:
    """The settling's manifest tables, its notes files left out, and its lines."""
    from .snapshot_review import MARKER

    cut.manifest["review"] = settled.review
    cut.manifest["markers"] = settled.markers
    for path in settled.notes_left_out:
        cut.excluded.append({"notes": path, "why": MARKER})
    found = settled.markers["sessions"]
    if found or settled.notes_left_out:
        cut.lines.append(f"markers: {len(settled.session_cuts)} sessions cut just before "
                         f"their first marker, {len(found) - len(settled.session_cuts)} "
                         f"settled otherwise, {len(settled.notes_left_out)} notes files "
                         "left out")
    if settled.review.get("ran"):
        cut.lines.append(f"review: {len(settled.review['listed'])} records listed, each "
                         "settled")


def _cut_list(cut: _Cut, *, exclude_sessions: Iterable[str],
              session_cuts: Mapping[str, float] | None = None) -> None:
    """The cut list: sessions writes it into the part folder."""
    api = sessions_api()
    made = api.make_cut_list(cut.ask.at, cut.part / CUT_LIST,
                             exclude_sessions=tuple(exclude_sessions),
                             session_cuts=dict(session_cuts or {}))
    cut.manifest["cut_list"] = {
        "entries": made.entries, "whole": made.whole, "cut": made.cut,
        "sessions": made.sessions, "sessions_cut": made.sessions_cut,
        "excluded": made.excluded, "later": made.later,
        "harnesses_left_out": list(made.left_out),
        "problems": [list(p) for p in made.problems],
    }
    cut.lines.append(f"transcripts: {made.sessions} sessions in {made.entries} files "
                     f"({made.cut} cut at the moment), {made.excluded} left out by name, "
                     f"{made.later} begun at or after it")
    for path, why in made.problems:
        cut.lines.append(f"  not read: {path}: {why}")


def sessions_api():
    """sessions' API at `SESSIONS_INTERFACE`. Raises `Refused` when the sessions installed
    doesn't offer it."""
    from moxi import modules

    found = modules.load("sessions", interface=SESSIONS_INTERFACE)
    if found.api is None:
        raise Refused(f"a snapshot needs sessions with interface {SESSIONS_INTERFACE}: "
                      f"{found.reason or found.state}", "upgrade moxi-sessions")
    return found.api


def _notes(cut: _Cut, notes_dirs: Sequence[Path], exclude: Sequence[str]) -> Path | None:
    """The notes copies: notes exports each notes folder as it stood at the moment.
    Returns the notes root's frozen copy at its final place, or None when the snapshot
    holds none."""
    from . import links

    link = links.load(links.NOTES, NOTES_INTERFACE)
    if not link.ready:
        cut.manifest["notes"] = {"held": False, "why": link.reason or link.state}
        cut.lines.append(f"notes: none frozen ({link.reason or link.state})")
        return None
    trees: list[dict[str, Any]] = []
    root = Path(link.api.root())
    held_root = None
    if root.is_dir():
        trees.append(_tree(cut, link.api, root, f"{NOTES_DIR}/{NOTES_ROOT_DIR}", exclude))
        held_root = cut.final / NOTES_DIR / NOTES_ROOT_DIR
    for n, source_dir in enumerate(notes_dirs, start=1):
        trees.append(_tree(cut, link.api, source_dir, f"{NOTES_DIR}/{n}", exclude))
    cut.manifest["notes"] = {"held": True, "root": str(root), "root_held": held_root is not None,
                             "folders": trees}
    return held_root


def _tree(cut: _Cut, api, source_dir: Path, copy: str, exclude: Sequence[str]) -> dict:
    try:
        found = api.tree_at(cut.ask.at, source_dir, cut.part / copy, exclude=list(exclude))
    except api.Refused as exc:
        raise Refused(f"notes folder {source_dir}: {exc}") from None
    except api.NotesError as exc:
        raise Refused(f"notes folder {source_dir} could not be frozen: {exc}") from None
    for path, why in found.left_out:
        cut.excluded.append({"notes": f"{source_dir}/{path}", "why": why})
    cut.lines.append(f"notes: {source_dir}: {found.files} files"
                     + (f", from commit {found.commit[:12]}" if found.commit else "")
                     + (f", {len(found.left_out)} left out" if found.left_out else ""))
    entry = {"live": str(source_dir), "copy": copy, "files": found.files,
             "left_out": [list(item) for item in found.left_out]}
    for key in ("commit", "committed_at", "lag_s", "in_commit"):
        value = getattr(found, key, None)
        if value is not None:
            entry[key] = value
    return entry


#: The keys each config copy sets, by module, over the operator's own.
CONFIG_KEYS = {
    "memory": {"guard.snapshot_read": True, "ingest.timer.enabled": False},
    "notes": {"export.after_snapshot": False, "snapshot.session_end": False,
              "snapshot.timer": False},
    "sessions": {"claude.archives": [], "codex.archives": [], "cowork.enabled": False,
                 "guard.transcript_read": True},
}

#: The keys each config copy leaves out, by module, so that each reads its default (empty)
#: in a seat: the lists that name the operator's hand-test notes, marker files, notes
#: folders and repos. Only a cut reads them, and a cut reads the live config.
CONFIG_LEFT_OUT = {
    "memory": ("snapshot.exclude_notes", "snapshot.marker_files", "snapshot.notes_dirs",
               "snapshot.repo_dirs"),
}


def write_config_copies(config_dir: Path, *, final: Path,
                        env: Mapping[str, str] | None = None,
                        notes_root: Path | None) -> None:
    """Copy memory's, sessions' and notes' config files into `config_dir/<module>/`,
    each with the keys of `CONFIG_KEYS` set and those of `CONFIG_LEFT_OUT` taken out (a
    table they leave empty with them), sessions' `cut_list` set to the snapshot's cut list
    at its final place `final`, and notes' `root` set to `notes_root`, the frozen notes
    root (left as the operator had it when the snapshot holds none). A module with no
    config file gets one holding only these keys.

    Each copy is written from the live file's parsed values, so it holds every other key
    with the value it had and none of the file's comments: a comment can name a hand test,
    and a seat can read the copy."""
    import tomllib

    from moxi import files
    from moxi.paths import Layout

    lock = config_dir / ".edit.lock"
    for module in sorted(CONFIG_KEYS):
        keys = dict(CONFIG_KEYS[module])
        if module == "sessions":
            keys["cut_list"] = str(final / CUT_LIST)
        if module == "notes" and notes_root is not None:
            keys["root"] = str(notes_root)
        dest = config_dir / module / "config.toml"
        files.private_dir(dest.parent)
        try:
            text = Layout(module).config_file(env).read_bytes()
        except (FileNotFoundError, NotADirectoryError):
            text = b""
        values = tomllib.loads(text.decode("utf-8"))
        files.atomic_write(dest, b"", mode=0o600)
        with files.edit_toml(dest, lock=lock) as document:
            for key, value in values.items():
                document[key] = files.toml_item(value)
            for key in CONFIG_LEFT_OUT.get(module, ()):
                _take_out(document, key)
            for key, value in keys.items():
                _set(document, key, value)
    lock.unlink(missing_ok=True)
    settings.check_text((config_dir / "memory" / "config.toml").read_text(encoding="utf-8"))


def _set(document, key: str, value: Any) -> None:
    from moxi import files

    *tables, last = key.split(".")
    here = document
    for name in tables:
        if name not in here:
            here[name] = {}
        here = here[name]
    here[last] = files.toml_item(value)


def _take_out(document, key: str) -> None:
    """Remove `key` from `document`, and each table above it that it leaves empty."""
    *tables, last = key.split(".")
    path = [document]
    for name in tables:
        here = path[-1].get(name)
        if not isinstance(here, Mapping):
            return
        path.append(here)
    path[-1].pop(last, None)
    for parent, name in zip(reversed(path[:-1]), reversed(tables), strict=True):
        if parent[name]:
            break
        del parent[name]


def _write_own_files(cut: _Cut, *, exclude_notes: Sequence[str]) -> None:
    """The snapshot's own files: the manifest and `excluded.jsonl`."""
    from moxi import files

    from . import index

    ask = cut.ask
    manifest = {
        "format": FORMAT, "name": ask.name, "id": cut.snapshot_id, "at": ask.at,
        "cut_at": time.time(), "schema": len(index.SCHEMA), "versions": _versions(),
        "params": {"exclude_notes": list(exclude_notes),
                   "exclude_sessions": list(ask.exclude_sessions),
                   "notes_dirs": list(ask.notes_dirs),
                   "repo_dirs": list(ask.repo_dirs),
                   "prompt_file": ask.prompt_file, "markers": list(ask.markers),
                   "keep_sessions": list(ask.keep_sessions),
                   "cut_sessions": list(ask.cut_sessions),
                   "keep_notes": list(ask.keep_notes),
                   "sweep_transcripts": ask.sweep_transcripts},
        "runs_left_out": len(ledger_sessions(cut.env)),
        **cut.manifest,
    }
    write_toml(cut.part / MANIFEST, manifest)
    lines = [json.dumps(item, sort_keys=True) for item in cut.excluded]
    files.atomic_write(cut.part / EXCLUDED, "".join(f"{line}\n" for line in lines),
                       mode=0o600)


def _versions() -> dict[str, str]:
    from importlib import metadata

    out = {}
    for package in PACKAGES:
        try:
            out[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            continue
    return out


def write_toml(path: Path, data: Mapping[str, Any]) -> None:
    """Write `data` as the new TOML file `path`, a None value left out."""
    from moxi import files

    lock = path.with_name(f".{path.name}.lock")
    with files.edit_toml(path, lock=lock) as document:
        for key, value in _plain(data).items():
            document[key] = files.toml_item(value)
    lock.unlink(missing_ok=True)


def _plain(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items() if v is not None}
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value if v is not None]
    return value


def freeze(top: Path, *, writable: Sequence[Path] = ()) -> None:
    """Make every file under `top` read-only, and every folder but those in `writable`
    and what they hold; `top` itself last."""
    keep = {os.path.abspath(p) for p in writable}
    for here, dirs, names_ in os.walk(top, topdown=True):
        dirs[:] = [d for d in dirs if os.path.abspath(os.path.join(here, d)) not in keep]
        for name in names_:
            path = os.path.join(here, name)
            if not os.path.islink(path):
                os.chmod(path, stat.S_IRUSR)
    for here, dirs, _names in sorted(os.walk(top), key=lambda item: -len(item[0])):
        if any(os.path.abspath(here) == k or os.path.abspath(here).startswith(k + os.sep)
               for k in keep):
            continue
        os.chmod(here, stat.S_IRUSR | stat.S_IXUSR)


def _set_aside(name: str, path: Path, aside: Path) -> None:
    """Rename the folder `path` of the snapshot `name` to the part folder `aside`. Where
    the system refuses, `Refused`, with the snapshot as it was."""
    from moxi import files

    try:
        files.replace(path, aside)
    except OSError as exc:
        _all, running = _runs(path)
        if running and os.name == "nt":
            raise Refused(f"{len(running)} runs of the memory snapshot {name} still use it, "
                          "and this system can't take its folder away until they end: "
                          f"{', '.join(running)}",
                          "wait for them to end, or end them, then try again") from exc
        raise Refused(f"the system didn't let the folder of the memory snapshot {name} be "
                      f"taken away ({exc.strerror or exc}), so the snapshot stays as it "
                      f"was: {path}",
                      "close any program or window that has it or a file in it open, check "
                      "that this account may rename it, then try again") from exc


def _put_back(name: str, aside: Path, path: Path) -> None:
    """Give the snapshot `name` its folder `path` back from the part folder `aside`."""
    from moxi import files

    try:
        files.replace(aside, path)
    except OSError as exc:
        raise Refused(f"the memory snapshot {name} is whole but no longer listed: the system "
                      f"didn't let its folder be put back ({exc.strerror or exc})",
                      f"rename {aside} to {path} before the next cut, which would remove "
                      "it") from exc


def _put_in_place(cut: _Cut) -> None:
    """Rename the cut's part folder to the snapshot's own. Where the system refuses,
    `Refused`."""
    from moxi import files

    try:
        files.replace(cut.part, cut.final)
    except OSError as exc:
        raise Refused(f"the system didn't let the new memory snapshot {cut.ask.name} be put "
                      f"in place ({exc.strerror or exc}), so the cut is dropped: {cut.part}",
                      "close any program or window that has the snapshots folder open, "
                      "check that this account may rename a folder in it, then cut it "
                      "again") from exc


def _rename(cut: _Cut) -> str | None:
    """The rename that ends the cut: under the snapshots lock, with the name still free,
    the part folder becomes the snapshot. With `replace`, a snapshot of the name that no
    run holds is first moved aside, and removed once the new one is in place, or put back
    when it can't be. Returns the id of the snapshot replaced, if any."""
    from moxi import files

    snaps = cut.part.parent
    with files.lock(snaps / SNAPSHOTS_LOCK, timeout_s=30):
        old_id = names(cut.env).get(cut.ask.name)
        if old_id is None:
            _put_in_place(cut)
            return None
        if not cut.ask.replace:
            raise Refused(f"a snapshot named {cut.ask.name} was cut while this one ran",
                          "choose another name")
        old = snaps / old_id
        _check_own_dir(cut.ask.name, old)
        _refuse_running(cut.ask.name, old, force=False)
        aside, aside_lock = snaps / f".{old_id}.part", snaps / f".{old_id}.part.lock"
        with _aside_lock(aside_lock):
            _set_aside(cut.ask.name, old, aside)
            try:
                _refuse_running(cut.ask.name, aside, force=False)
                _put_in_place(cut)
            except Refused:
                _put_back(cut.ask.name, aside, old)
                raise
            try:
                remove_tree(aside)
            except OSError:
                pass                        # a later cut removes the part folder left
    return old_id


# -- cutting one again -------------------------------------------------------------------

def ask_like(like: str, *, name: str, more: Ask | None = None,
             env: Mapping[str, str] | None = None) -> Ask:
    """The cut of a snapshot named `name` at the moment of the snapshot `like`, with the
    parameters its manifest recorded: the notes globs it left out, the sessions it left
    out, kept and cut, the notes files it kept, every notes folder and marker file it
    read, every repo it cloned, its prompt file and whether it swept the transcripts. The lists of `more` are
    added to those, its `sweep_transcripts` and `replace` taken; its `at` is not read.
    The cut's `like` names `like`, so `add` joins in none of config's lists of today and
    checks each file against the SHA-256 it recorded and each repo and notes folder
    against the commit it recorded. Raises `Refused` when `like`
    names no snapshot whose manifest can be read."""
    _like_id, found = _manifest(like, env)
    params = found.get("params")
    if not isinstance(params, Mapping):
        raise Refused(f"the memory snapshot {like} records no parameters",
                      f"cut {name} with --at and its options instead of --like")
    notes = found.get("notes") if isinstance(found.get("notes"), Mapping) else {}
    held_dirs = [f.get("live") for f in notes.get("folders") or ()
               if isinstance(f, Mapping) and f.get("copy") != f"{NOTES_DIR}/{NOTES_ROOT_DIR}"]
    repos = found.get("repos") if isinstance(found.get("repos"), Mapping) else {}
    held_repos = [f.get("live") for f in repos.get("folders") or () if isinstance(f, Mapping)]
    markers = found.get("markers") if isinstance(found.get("markers"), Mapping) else {}
    marker_files = [f.get("path") for f in markers.get("files") or () if isinstance(f, Mapping)]
    more = more or Ask(name=name, at=0.0)

    def joined(recorded: Any, added: Sequence[str]) -> tuple[str, ...]:
        kept = [v for v in (recorded or ()) if isinstance(v, str)]
        return tuple(dict.fromkeys((*kept, *added)))

    prompt = params.get("prompt_file")
    return Ask(
        name=name, at=float(found["at"]),
        exclude_notes=joined(params.get("exclude_notes"), more.exclude_notes),
        exclude_sessions=joined(params.get("exclude_sessions"), more.exclude_sessions),
        notes_dirs=joined([*(params.get("notes_dirs") or ()), *held_dirs], more.notes_dirs),
        repo_dirs=joined(held_repos, more.repo_dirs),
        prompt_file=more.prompt_file or (prompt if isinstance(prompt, str) else None),
        markers=joined([*(params.get("markers") or ()), *marker_files], more.markers),
        keep_sessions=joined(params.get("keep_sessions"), more.keep_sessions),
        cut_sessions=joined(params.get("cut_sessions"), more.cut_sessions),
        keep_notes=joined(params.get("keep_notes"), more.keep_notes),
        sweep_transcripts=bool(params.get("sweep_transcripts")) or more.sweep_transcripts,
        replace=more.replace, like=like)


def _manifest(name: str, env: Mapping[str, str] | None) -> tuple[str, dict[str, Any]]:
    """The id of the snapshot `name` and its manifest, as written. Raises `Refused` when
    there is none, or it can't be read."""
    import tomllib

    check_name(name)
    snapshot_id = names(env).get(name)
    if snapshot_id is None:
        raise Refused(f"there is no memory snapshot named {name}",
                      "name one moxi memory snapshot list shows")
    path = snapshots_dir(env) / snapshot_id / MANIFEST
    try:
        with open(path, "rb") as fh:
            found = tomllib.load(fh)
    except (OSError, ValueError) as exc:
        raise Refused(f"the memory snapshot's manifest {path} can't be read ({exc})") from None
    if not isinstance(found.get("at"), int | float) or isinstance(found.get("at"), bool):
        raise Refused(f"the memory snapshot's manifest {path} names no moment")
    return snapshot_id, found


# -- keeping them ------------------------------------------------------------------------

def schema_readable(schema: Any) -> bool:
    """Whether installed memory reads a snapshot cut under the index schema `schema`."""
    from . import index

    return (isinstance(schema, int) and not isinstance(schema, bool)
            and 1 <= schema <= len(index.SCHEMA))


def listed(env: Mapping[str, str] | None = None, *, decay: bool = True) -> list[Kept]:
    """Every snapshot, by name. With `decay`, each one's cut list is checked as a read
    through it checks it. Reads, and writes nothing."""
    out = []
    for name in sorted(names(env)):
        try:
            out.append(find(name, env, decay=decay))
        except Refused:
            continue
    return out


def find(name: str, env: Mapping[str, str] | None = None, *, decay: bool = True) -> Kept:
    """The snapshot `name`, as `listed` reads it. Raises `Refused` when there is none."""
    snapshot_id, found = _manifest(name, env)
    path = snapshots_dir(env) / snapshot_id
    marks = []
    fmt = found.get("format")
    if not isinstance(fmt, int) or fmt > FORMAT:
        marks.append(NEWER_FORMAT)
    if not schema_readable(found.get("schema")):
        marks.append(OLD_SCHEMA)
    runs, running = _runs(path)
    check, why = _decay(path) if decay else (None, None)
    cut_at = found.get("cut_at")
    return Kept(name=name, snapshot_id=path.name, path=path, at=float(found["at"]),
                cut_at=float(cut_at) if isinstance(cut_at, int | float) else None,
                schema=found.get("schema"), marks=tuple(marks), runs=runs,
                running=running, decay=check, decay_why=why, manifest=found)


def _runs(snapshot_dir: Path) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The snapshot's run folders, and those whose lock is held or can't be read. A run
    folder that can't be listed counts as one held; an entry that is a link is no run."""
    from moxi import files

    from .snapshot_seat import RUN_LOCK

    runs_dir = snapshot_dir / RUNS_DIR
    try:
        found = sorted(os.listdir(runs_dir))
    except (FileNotFoundError, NotADirectoryError):
        return (), ()
    except OSError:
        return (RUNS_DIR,), (RUNS_DIR,)
    runs, running = [], []
    for name in found:
        run = runs_dir / name
        if os.path.islink(run) or not run.is_dir():
            continue
        runs.append(name)
        lock = run / RUN_LOCK
        try:
            held = os.path.islink(lock) or files.lock_held(lock)
        except OSError:
            held = True
        if held:
            running.append(name)
    return tuple(runs), tuple(running)


def _decay(snapshot_dir: Path) -> tuple[Any, str | None]:
    """sessions' check of the snapshot's cut list, or None and why it couldn't run."""
    from moxi import modules
    from moxi.config import ConfigError

    loaded = modules.load("sessions", interface=DECAY_SESSIONS_INTERFACE)
    if loaded.api is None:
        return None, (f"needs moxi-sessions with interface {DECAY_SESSIONS_INTERFACE}: "
                      f"{loaded.reason or loaded.state}")
    try:
        return loaded.api.check_cut_list(cut_list_file(snapshot_dir)), None
    except (OSError, ValueError, ConfigError) as exc:
        return None, f"the cut list can't be checked ({exc})"


def _check_own_dir(name: str, path: Path) -> None:
    """Refuse a snapshot folder that is a link, or no folder: it is not removed."""
    if os.path.islink(path) or not path.is_dir():
        raise Refused(f"the memory snapshot {name} at {path} is not a folder of its own "
                      "(a link, or no folder), so it is not removed",
                      f"take {path} away by hand")


def _refuse_running(name: str, snapshot_dir: Path, *, force: bool) -> tuple[str, ...]:
    """The runs of the snapshot whose lock is held; unless `force`, `Refused` when
    there is one."""
    _all, running = _runs(snapshot_dir)
    if running and not force:
        raise Refused(f"{len(running)} runs of the memory snapshot {name} still hold their "
                      f"lock: {', '.join(running)}",
                      "wait for them to end, or remove the snapshot anyway with --force")
    return running


def remove(name: str, *, force: bool = False,
           env: Mapping[str, str] | None = None) -> Removed:
    """Take away the snapshot `name`: its own folder under the snapshots folder, found
    by the name its manifest holds, with its runs; the runs ledger stays. Refuses while a
    run's lock is held, unless `force`, and refuses a snapshot folder that is a link or
    that the system doesn't let go, as Windows doesn't while a run holds its lock. The
    folder is first renamed to a part folder under its lock, so a remove that is killed
    is finished by the next cut."""
    from moxi import files

    check_name(name)
    snaps = snapshots_dir(env)
    snapshot_id = names(env).get(name)
    if snapshot_id is None:
        raise Refused(f"there is no memory snapshot named {name}",
                      "name one moxi memory snapshot list shows")
    path = snaps / snapshot_id
    _check_own_dir(name, path)
    with files.lock(snaps / SNAPSHOTS_LOCK, timeout_s=30):
        if names(env).get(name) != snapshot_id:
            raise Refused(f"the memory snapshot {name} changed while it was being removed",
                          "list the snapshots and try again")
        runs, _running = _runs(path)
        forced = _refuse_running(name, path, force=force)
        aside, aside_lock = snaps / f".{snapshot_id}.part", snaps / f".{snapshot_id}.part.lock"
        left = None
        with _aside_lock(aside_lock):
            _set_aside(name, path, aside)
            try:
                late = _refuse_running(name, aside, force=force)
            except Refused:
                _put_back(name, aside, path)
                raise
            try:
                remove_tree(aside)
            except OSError:
                left = aside                # a later cut removes the part folder left
    return Removed(name, snapshot_id, path, runs,
                   tuple(dict.fromkeys((*forced, *late))), left)


__all__ = [
    # keep-sorted start
    "Added",
    "Ask",
    "CACHE_DIR",
    "CONFIG_DIR",
    "CONFIG_KEYS",
    "CONFIG_LEFT_OUT",
    "CUT_LIST",
    "DECAY_SESSIONS_INTERFACE",
    "EMPTIED_TABLES",
    "EXCLUDED",
    "FORMAT",
    "Kept",
    "MANIFEST",
    "NAME_MAX_CHARS",
    "NEWER_FORMAT",
    "NOTES_DIR",
    "NOTES_INTERFACE",
    "NOTES_ROOT_DIR",
    "OLD_CUT_LIST",
    "OLD_SCHEMA",
    "PACKAGES",
    "RUNS_DIR",
    "RUNS_LEDGER",
    "Refused",
    "Removed",
    "SESSIONS_INTERFACE",
    "SNAPSHOTS_DIR",
    "SNAPSHOTS_LOCK",
    "STATE_TEMPLATE_DIR",
    "add",
    "ask_like",
    "check_name",
    "copy_state",
    "cut_list_file",
    "find",
    "freeze",
    "ledger_path",
    "ledger_sessions",
    "listed",
    "make_state_template",
    "names",
    "remove",
    "remove_stale_parts",
    "remove_tree",
    "schema_readable",
    "sessions_api",
    "sessions_in_ledger",
    "snapshots_dir",
    "write_config_copies",
    "write_toml",
    # keep-sorted end
]
