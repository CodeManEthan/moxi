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
- `cut-list.jsonl`, sessions' list of the transcript files as they stood at the moment,
  each with the byte it is read to (`moxi_sessions.api.make_cut_list`);
- `cache/memory/index/`, the trimmed copy of the index, laid out as memory's cache
  directory lays out the live one (`moxi_memory.snapshot_index`);
- `state-template/`, memory's state as it stood at the moment: the session table with
  only the sessions the trimmed index holds, the queues emptied, and the lines of the
  earlier recalls' log dated before the moment; each run of a seat copies it;
- `config/`, copies of memory's, sessions' and notes' config files with the keys a
  snapshot sets (`CONFIG_KEYS`) replaced;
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
from dataclasses import dataclass, field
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
CUT_LIST = "cut-list.jsonl"
CACHE_DIR = "cache"
STATE_TEMPLATE_DIR = "state-template"
CONFIG_DIR = "config"
NOTES_DIR = "notes"
RUNS_DIR = "runs"
#: The folder of the notes root's frozen copy, under `NOTES_DIR`.
NOTES_ROOT_DIR = "root"
#: The manifest's format version.
FORMAT = 1
#: The longest name a snapshot may take.
NAME_MAX_CHARS = 40
#: The sessions interface the cut speaks: the cut list and the marker sweep.
SESSIONS_INTERFACE = 12
#: The notes interface the cut speaks: a notes folder as it stood at a moment.
NOTES_INTERFACE = 3
#: The tables of the state template that start empty.
EMPTIED_TABLES = ("prompt_notes", "rebuild", "request", "unfinished", "waiting")
#: The packages whose versions the manifest records.
PACKAGES = ("moxi", "moxi-memory", "moxi-notes", "moxi-sessions")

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
    paths are as given."""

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


@dataclass(frozen=True)
class Added:
    """A snapshot `add` cut: its name, id, folder and moment, and the lines that say what
    it holds."""

    name: str
    snapshot_id: str
    path: Path
    at: float
    lines: tuple[str, ...] = ()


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
    config = settings.read(env)
    if ask.name in names(env):
        raise Refused(f"a snapshot named {ask.name} exists", "choose another name")
    notes_dirs = _notes_dirs(ask, config)
    exclude_notes = (*config["snapshot.exclude_notes"], *ask.exclude_notes)
    from . import snapshot_index, snapshot_repo, snapshot_review

    review = snapshot_review.prepare(ask, config, env=env)
    snapshot_index.check_caught_up(ask.at, env=env)
    repo_plans = snapshot_repo.prepare(ask, config, env=env, notes_dirs=notes_dirs,
                                       exclude=exclude_notes, markers=review.markers)
    with _cutting(env) as (snapshot_id, part):
        cut = _Cut(ask, snapshot_id, part, snapshots_dir(env) / snapshot_id, env)
        _note(say, f"cutting {ask.name} into {part}")
        db = snapshot_index.copy_index(part, env=env)
        template = part / STATE_TEMPLATE_DIR / _state_name()
        copy_state(template, env=env)
        runs = ledger_sessions(env)
        held = _notes(cut, notes_dirs, exclude_notes)
        snapshot_repo.write(cut, repo_plans)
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
        _rename(cut)
    return Added(ask.name, snapshot_id, cut.final, ask.at, tuple(cut.lines))


def _note(say, line: str) -> None:
    if say is not None:
        say(line)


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
    part folder is removed when the block raises; its lock file when the block ends."""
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
                remove_tree(part)
                raise
    finally:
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
    Returns the ids removed."""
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
        except (files.LockTimeout, RuntimeError):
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
    "sessions": {"claude.account_dirs": [], "claude.archives": [], "codex.archives": [],
                 "cowork.enabled": False, "guard.transcript_read": True},
}


def write_config_copies(config_dir: Path, *, final: Path,
                        env: Mapping[str, str] | None = None,
                        notes_root: Path | None) -> None:
    """Copy memory's, sessions' and notes' config files into `config_dir/<module>/`,
    each with the keys of `CONFIG_KEYS` set, sessions' `cut_list` set to the snapshot's
    cut list at its final place `final`, and notes' `root` set to `notes_root`, the
    frozen notes root (left as the operator had it when the snapshot holds none). A
    module with no config file gets one holding only these keys."""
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
        files.atomic_write(dest, text, mode=0o600)
        with files.edit_toml(dest, lock=lock) as document:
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


def _rename(cut: _Cut) -> None:
    """The rename that ends the cut: under the snapshots lock, with the name still free,
    the part folder becomes the snapshot."""
    from moxi import files

    snaps = cut.part.parent
    with files.lock(snaps / SNAPSHOTS_LOCK, timeout_s=30):
        if cut.ask.name in names(cut.env):
            raise Refused(f"a snapshot named {cut.ask.name} was cut while this one ran",
                          "choose another name")
        os.rename(cut.part, cut.final)


__all__ = [
    # keep-sorted start
    "Added",
    "Ask",
    "CACHE_DIR",
    "CONFIG_DIR",
    "CONFIG_KEYS",
    "CUT_LIST",
    "EMPTIED_TABLES",
    "EXCLUDED",
    "FORMAT",
    "MANIFEST",
    "NAME_MAX_CHARS",
    "NOTES_DIR",
    "NOTES_INTERFACE",
    "NOTES_ROOT_DIR",
    "PACKAGES",
    "RUNS_DIR",
    "RUNS_LEDGER",
    "Refused",
    "SESSIONS_INTERFACE",
    "SNAPSHOTS_DIR",
    "SNAPSHOTS_LOCK",
    "STATE_TEMPLATE_DIR",
    "add",
    "check_name",
    "copy_state",
    "freeze",
    "ledger_path",
    "ledger_sessions",
    "make_state_template",
    "names",
    "remove_stale_parts",
    "remove_tree",
    "sessions_api",
    "sessions_in_ledger",
    "snapshots_dir",
    "write_config_copies",
    "write_toml",
    # keep-sorted end
]
