"""Finding records: one session's (`find`), every source under a root (`sources`), and a
session's subagents (`subagents`), for every supported harness.

**`find(harness, session_id, *, root=None, include_archives=False)`** asks each root in
turn for the session and stops at the first that holds it. Every root asked is a `Probe` with its outcome: `hit`
(with what it found), `miss` (the root was read and holds none), `unreadable: <why>` (the
root could not be read: an absent or unmounted root is this, never a miss) or `refused:
<why>` (the id is not one the search looks up, so nothing was looked at). Only `miss` says
the record is absent. A Claude root holds one transcript per session; a Codex root can hold
several rollout files for one thread, and `find` returns each of them, a compressed one
(`.jsonl.zst`) marked `compressed`, for the caller to choose from; OpenCode's database is
asked for the session's row. With no root it asks the live root only, unless the caller
asks for archives by name: `include_archives=True` asks the live root, then each archive
folder of the harness in order (`moxi_sessions.archives`), testing those folders together
first, once, only when the live root doesn't hold the session. A folder that doesn't
answer is `unreadable: <why>`, never `miss`, and `Found.unknown` says the session may be
there.

**`corpus(harness, *, since=None, heads=True)`** lists every folder of a harness, the live
root and then its archive folders in order, one `Listing` each. A later folder's listing
leaves out every source whose session id an earlier folder holds, whatever its time, and
counts them in `shadowed`. See `corpus`.

**`sources(harness, *, root=None, modified_since=None, heads=True)`** lists every source
under a root, for a caller that walks a whole corpus. Each file source carries its reuse
keys (`size`, `mtime_ns`, `dev`, `ino`) from the one stat the listing takes of it, and with
`heads` its `Header` read from the file's head up to that size (a Codex rollout's import
marks among its facts). A root that is missing or cannot be listed is `ok=False` with a
reason, never an empty listing; a directory or file under it that cannot be read is named in
`unreadable`, and the walk goes on.

**`subagents(source)`** lists the subagents of one session, in one of four states:
`listed`, `none` (the place was read and holds none), `unreadable` (the place could not be
read, with the reason; never read as none) and `unsupported` (sessions cannot find this
harness's subagents, with the reason; no harness sessions reads answers it today). A
listing says nothing about whether a subagent is still running.

A listing entry from `sources` or `subagents` carries the file's size when it was listed;
a read of the entry stops there, so the listing and the records read under it agree.

Each root is the one the caller hands in, else the harness's configured or default root
(`source.root`), and with `include_archives` or `corpus` the archive folders sessions'
config names. No search reaches a root its caller did not give or configure. Nothing here
writes in any root; an archive folder is opened read only, as a live root is.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import archives, claude, codex
from .errors import Unreadable
from .shape import (ANTIGRAVITY, CLAUDE, CODEX, GROK, HARNESSES, MUSE, OPENCODE,
                    UNKNOWN)
from .source import (WORKFLOW_DIR, Header, Source, claude_header, codex_head,
                     codex_header, grok_header, opencode_header, root as default_root,
                     sessions_root_of, sidecar_labels, simple_header, unpack)

HIT = claude.HIT
MISS = claude.MISS
UNREADABLE = claude.UNREADABLE
REFUSED = claude.REFUSED

#: A Claude Code main transcript's name: `<session uuid>.jsonl`.
SESSION_FILE = re.compile(
    r"^([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.jsonl$", re.I)
#: A Claude Code session's directory beside its transcript: `<session uuid>`.
SESSION_DIR = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
#: A Claude Code subagent's file: `agent-<agent id>.jsonl`.
AGENT_FILE = re.compile(r"^agent-([A-Za-z0-9_-]+)\.jsonl$")

#: A subagent listing's states.
LISTED = "listed"
NONE = "none"
UNSUPPORTED = "unsupported"


def _roots(harness: str, root: Any) -> list[Path]:
    """The roots to ask, in order: `root` as given (one path or several), else the
    harness's own."""
    if root is None:
        return [default_root(harness)]
    if isinstance(root, (str, os.PathLike)):
        return [Path(root)]
    return [Path(item) for item in root]


def _harness(harness: str) -> str:
    if harness not in HARNESSES:
        raise ValueError(f"{harness!r} is not a harness sessions reads")
    return harness


# --- find ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Hit:
    """One source a probe found: its `Source`, and whether it is a compressed Codex
    rollout, which sessions does not read."""

    source: Source
    compressed: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {"path": self.source.path, "session_id": self.source.session_id,
                "agent_id": self.source.agent_id, "compressed": self.compressed}


@dataclass(frozen=True)
class Probe:
    """One root, asked once for one session, and what asking said. `outcome` is `hit`,
    `miss`, `unreadable: <why>` or `refused: <why>`; `hits` holds what a hit found."""

    root: str
    outcome: str
    hits: tuple[Hit, ...] = ()

    @property
    def hit(self) -> bool:
        return self.outcome == HIT

    def as_dict(self) -> dict[str, Any]:
        return {"root": self.root, "outcome": self.outcome,
                "hits": [hit.as_dict() for hit in self.hits]}


@dataclass(frozen=True)
class Found:
    """What `find` found: every root it asked, in order, and the hits of the one that held
    the session. `found` is false when no root did; only a probe whose outcome is `miss`
    says a root holds no record of the session. `unknown` is true when no root held it and
    at least one couldn't be read or didn't answer: the session may be there."""

    harness: str
    session_id: str
    probes: tuple[Probe, ...]

    @property
    def hits(self) -> tuple[Hit, ...]:
        for probe in self.probes:
            if probe.hit:
                return probe.hits
        return ()

    @property
    def found(self) -> bool:
        return bool(self.hits)

    @property
    def unknown(self) -> bool:
        return not self.found and any(probe.outcome.startswith(UNREADABLE)
                                      for probe in self.probes)

    def as_dict(self) -> dict[str, Any]:
        return {"harness": self.harness, "session_id": self.session_id,
                "found": self.found, "unknown": self.unknown,
                "hits": [hit.as_dict() for hit in self.hits],
                "probes": [probe.as_dict() for probe in self.probes]}


def _refused(session_id: Any) -> str | None:
    if not isinstance(session_id, str) or not claude.SAFE_ID_RE.match(session_id):
        return (f"{REFUSED}: {session_id!r} is not a session id the search looks up")
    return None


def _probe_claude(root: Path, session_id: str) -> Probe:
    probe = claude.probe_root(root, session_id)
    if not probe.hit:
        return Probe(probe.root, probe.outcome)
    return Probe(probe.root, HIT, (Hit(Source(CLAUDE, probe.path, session_id)),))


def _probe_codex(root: Path, thread_id: str) -> Probe:
    try:
        # Codex writes thread ids in lower case, in names and lines alike.
        paths = codex.find_rollout(root, thread_id.lower())
    except OSError as exc:
        return Probe(str(root), f"{UNREADABLE}: {exc.strerror or exc}")
    if not paths:
        return Probe(str(root), MISS)
    hits = []
    for path in paths:
        match = codex.NAME_RE.match(path.name)
        hits.append(Hit(Source(CODEX, str(path), match.group("thread")),
                        compressed=match.group("zst") is not None))
    return Probe(str(root), HIT, tuple(hits))


def _probe_opencode(database: Path, session_id: str) -> Probe:
    from .opencode import MissingSession, Snapshot

    try:
        with Snapshot(database) as snap:
            row = snap.session(session_id)
    except MissingSession:
        return Probe(str(database), MISS)
    except Unreadable as exc:
        return Probe(str(database), f"{UNREADABLE}: {exc.reason}")
    agent_id = row.id if row.parent_id is not None else None
    return Probe(str(database), HIT,
                 (Hit(Source(OPENCODE, str(database), row.id, agent_id)),))


def _probe_grok(root: Path, session_id: str) -> Probe:
    try:
        paths = sorted(path for group in root.iterdir() if group.is_dir()
                       if (path := group / session_id / "updates.jsonl").is_file())
    except OSError as exc:
        return Probe(str(root), f"{UNREADABLE}: {exc.strerror or exc}")
    if not paths:
        return Probe(str(root), MISS)
    return Probe(str(root), HIT, tuple(Hit(Source(GROK, str(path), session_id))
                                       for path in paths))


def _probe_muse(root: Path, session_id: str) -> Probe:
    try:
        paths = sorted(path for path in root.glob(f"*/*/*/{session_id}/session.jsonl")
                       if path.is_file())
    except OSError as exc:
        return Probe(str(root), f"{UNREADABLE}: {exc.strerror or exc}")
    hits = tuple(Hit(Source(MUSE, str(path), session_id)) for path in paths)
    return Probe(str(root), HIT if hits else MISS, hits)


def _probe_antigravity(root: Path, session_id: str) -> Probe:
    path = root / "brain" / session_id / ".system_generated" / "logs" / "transcript.jsonl"
    try:
        found = path.is_file()
    except OSError as exc:
        return Probe(str(root), f"{UNREADABLE}: {exc.strerror or exc}")
    hits = (Hit(Source(ANTIGRAVITY, str(path), session_id)),) if found else ()
    return Probe(str(root), HIT if found else MISS, hits)


_PROBES = {CLAUDE: _probe_claude, CODEX: _probe_codex, OPENCODE: _probe_opencode,
           MUSE: _probe_muse, GROK: _probe_grok, ANTIGRAVITY: _probe_antigravity}

def find(harness: str, session_id: str, *, root: Any = None,
         include_archives: bool = False) -> Found:
    """Where `harness` keeps `session_id`'s records.

    `root` is one root or several, asked in order until one holds the session: Claude
    Code projects roots, Codex sessions roots, or OpenCode databases. None asks the
    harness's configured or default root (`source.root`), and raises
    `moxi.config.ConfigError` when the config file cannot be read. Never raises for what a
    root holds or whether it can be read: each is a probe's outcome.

    `include_archives` (with no `root`) asks the harness's archive folders after the live
    root, in config order, when the live root doesn't hold the session. Those folders are
    tested together first (`archives.archive_answers`), one wait at most; a folder that doesn't
    answer is probed as `unreadable: <why>`, and the search goes on to the next. Without
    it no archive folder is asked and no test starts. Raises ValueError when `root` is
    given too.
    """
    _harness(harness)
    if include_archives and root is not None:
        raise ValueError("find takes a root or include_archives, not both")
    roots = _roots(harness, root)
    why = _refused(session_id)
    if why is not None:
        return Found(harness, str(session_id), tuple(Probe(str(r), why) for r in roots))
    probes = []
    for each in roots:
        probe = _PROBES[harness](each, session_id)
        probes.append(probe)
        if probe.hit:
            return Found(harness, session_id, tuple(probes))
    if include_archives:
        asked_dirs = archives.archive_dirs(harness)
        said = archives.archive_answers(asked_dirs) if asked_dirs else {}
        for archive_dir in asked_dirs:
            answer = said[archive_dir]
            if not answer.ok:
                probes.append(Probe(archive_dir, f"{UNREADABLE}: {answer.reason}"))
                continue
            probe = _PROBES[harness](Path(archive_dir), session_id)
            probes.append(probe)
            if probe.hit:
                break
    return Found(harness, session_id, tuple(probes))


# --- sources --------------------------------------------------------------------------------

@dataclass(frozen=True)
class Listed:
    """One source a listing found.

    * `source`: the `Source` to read. A read of this entry stops at `size`.
    * `kind`: `main` or `subagent` for Claude Code (a workflow agent is a `subagent` with
      a `workflow_id`), `rollout` for Codex, `session` for OpenCode.
    * `rel_path`: the file's path under the root, with `/` between parts; None for an
      OpenCode session.
    * `size`, `mtime_ns`, `dev`, `ino`: the file's reuse keys, from the one stat the
      listing took; None for an OpenCode session, whose rows a cursor follows instead.
    * `compressed`: a compressed Codex rollout (`.jsonl.zst`), which sessions does not
      read.
    * `workflow_id`: a Claude workflow agent's `wf_<id>` directory, else None.
    * `header`: the source's `Header` when the listing read heads and the source could be
      read, else None.
    """

    source: Source
    kind: str
    rel_path: str | None = None
    size: int | None = None
    mtime_ns: int | None = None
    dev: int | None = None
    ino: int | None = None
    compressed: bool = False
    workflow_id: str | None = None
    header: Header | None = None
    sidecar_stat: tuple[int, int, int, int] | None = None


@dataclass(frozen=True)
class Listing:
    """What one listing of a root found. `ok` false is not an empty listing: the root
    could not be listed at all, and `reason` says why. `unreadable` holds `(path,
    reason)` for each directory or file under the root that could not be read; the
    listing went on past it. `imports` is the Codex imports file as read once for the
    listing (`codex.Imports`), else None. Iterating a listing gives its entries.

    From `corpus` only: `is_archive` marks an archive folder (the live root is not one);
    `absent` marks a root that does not exist (`ok` false); `empty` marks a root listed
    whose top level holds no entry at all; `shadowed` counts the sources left out because
    an earlier folder holds their session. `ok` speaks of the top level only."""

    harness: str
    root: str
    ok: bool
    reason: str | None = None
    entries: tuple[Listed, ...] = ()
    unreadable: tuple[tuple[str, str], ...] = ()
    imports: Any = None
    is_archive: bool = False
    absent: bool = False
    empty: bool = False
    shadowed: int = 0

    def __iter__(self) -> Iterator[Listed]:
        return iter(self.entries)

    def __len__(self) -> int:
        return len(self.entries)


def _root_unlistable(root: Path, what: str) -> str | None:
    """Why `root` cannot be listed, or None."""
    try:
        if not root.is_dir():
            how = "does not exist" if not root.exists() else "is not a directory"
            return f"{what} {how} (unmounted?)"
        with os.scandir(root):
            return None
    except OSError as exc:
        return f"{what} unreadable: {exc.strerror or exc}"


#: How a `corpus` listing names an entry it listed and then found gone.
GONE = "listed, then not found"


class _Walk:
    """One listing's walk: the directories it could not list, and the stat of each file.

    For `corpus`, `gone_is_error` records an entry listed and then found gone, since a
    mount that drops partway often shows as files not found; `held` collects the session
    id of every source the walk names, whatever its time; and a source whose session is
    in `shadow` is counted in `shadowed` and left out without a stat."""

    def __init__(self, root: Path, modified_since: float | None, *,
                 gone_is_error: bool = False, shadow: frozenset[str] = frozenset()):
        self.root = root
        self.since_ns = (None if modified_since is None
                         else int(modified_since * 1_000_000_000))
        self.unreadable: list[tuple[str, str]] = []
        self.gone_is_error = gone_is_error
        self.shadow = shadow
        self.held: set[str] = set()
        self.shadowed = 0

    def rel(self, path: str | Path) -> str:
        return Path(path).relative_to(self.root).as_posix()

    def _gone(self, path: str | Path) -> None:
        if self.gone_is_error:
            self.unreadable.append((self.rel(path), GONE))

    def entries(self, target_dir: Path, *, listed: bool = False) -> list[os.DirEntry]:
        """`target_dir`'s entries by name, or none when it cannot be listed (noted). A
        directory that isn't there is noted only when it was `listed` (an entry of a
        listing, not a place looked in by name) and gone counts as an error."""
        try:
            with os.scandir(target_dir) as it:
                return sorted(it, key=lambda e: e.name)
        except FileNotFoundError:
            if listed:
                self._gone(target_dir)
            return []
        except OSError as exc:
            self.unreadable.append((self.rel(target_dir), exc.strerror or str(exc)))
            return []

    def stat(self, entry: os.DirEntry, session_id: str | None = None) -> os.stat_result | None:
        """The file's one stat, or None when it is gone, unreadable (noted), older than
        `modified_since`, or of a session in `shadow` (counted)."""
        if session_id is not None:
            if session_id in self.shadow:
                self.shadowed += 1
                return None
            self.held.add(session_id)
        try:
            st = entry.stat()
        except FileNotFoundError:
            self._gone(entry.path)
            return None
        except OSError as exc:
            self.unreadable.append((self.rel(entry.path), exc.strerror or str(exc)))
            return None
        if self.since_ns is not None and st.st_mtime_ns < self.since_ns:
            return None
        return st

    def header(self, source: Source, size: int, read) -> Header | None:
        """`read(source, handle, size)` over the file, or None when it cannot be opened
        (noted)."""
        try:
            with open(source.path, "rb") as fh:
                return read(source, fh, size)
        except FileNotFoundError:
            self._gone(source.path)
            return None
        except OSError as exc:
            self.unreadable.append((self.rel(source.path), exc.strerror or str(exc)))
            return None


def _is_dir(entry: os.DirEntry) -> bool:
    try:
        return entry.is_dir()
    except OSError:
        return False


def _is_file(entry: os.DirEntry) -> bool:
    try:
        return entry.is_file()
    except OSError:
        return False


def _listed(source: Source, kind: str, walk: _Walk, st: os.stat_result, *,
            header: Header | None = None, **more: Any) -> Listed:
    return Listed(source=source, kind=kind, rel_path=walk.rel(source.path),
                  size=st.st_size, mtime_ns=st.st_mtime_ns, dev=st.st_dev, ino=st.st_ino,
                  header=header, **more)


def _claude_agents(walk: _Walk, agents_dir: Path, session_id: str,
                   workflow_id: str | None, *, heads: bool,
                   listed: bool = False) -> Iterator[Listed]:
    for entry in walk.entries(agents_dir, listed=listed):
        matched = AGENT_FILE.match(entry.name)
        if not matched or not _is_file(entry):
            continue
        st = walk.stat(entry, session_id)
        if st is None:
            continue
        source = Source(CLAUDE, entry.path, session_id, matched.group(1))
        header = walk.header(source, st.st_size, claude_header) if heads else None
        yield _listed(source, "subagent", walk, st, header=header,
                      workflow_id=workflow_id)


def _claude_sources(root: Path, walk: _Walk, *, heads: bool) -> list[Listed]:
    out: list[Listed] = []
    for project in walk.entries(root):
        if not _is_dir(project):
            continue
        for entry in walk.entries(Path(project.path), listed=True):
            matched = SESSION_FILE.match(entry.name)
            if matched:
                if not _is_file(entry):
                    continue
                st = walk.stat(entry, matched.group(1))
                if st is None:
                    continue
                source = Source(CLAUDE, entry.path, matched.group(1))
                header = walk.header(source, st.st_size, claude_header) if heads else None
                out.append(_listed(source, "main", walk, st, header=header))
                continue
            if not (SESSION_DIR.match(entry.name) and _is_dir(entry)):
                continue
            subagents = Path(entry.path) / "subagents"
            out.extend(_claude_agents(walk, subagents, entry.name, None, heads=heads))
            for run in walk.entries(subagents / "workflows"):
                if WORKFLOW_DIR.match(run.name) and _is_dir(run):
                    out.extend(_claude_agents(walk, Path(run.path), entry.name, run.name,
                                              heads=heads, listed=True))
    return out


def _codex_sources(root: Path, walk: _Walk, *, heads: bool,
                   imports: codex.Imports) -> list[Listed]:
    out: list[Listed] = []

    def read(source: Source, handle, size: int) -> Header:
        return codex_header(source, codex_head(handle, size), imports)

    for year in walk.entries(root):
        if not _is_dir(year):
            continue
        for month in walk.entries(Path(year.path), listed=True):
            if not _is_dir(month):
                continue
            for day in walk.entries(Path(month.path), listed=True):
                if not _is_dir(day):
                    continue
                for entry in walk.entries(Path(day.path), listed=True):
                    matched = codex.NAME_RE.match(entry.name)
                    if not matched or not _is_file(entry):
                        continue
                    st = walk.stat(entry, matched.group("thread").lower())
                    if st is None:
                        continue
                    compressed = matched.group("zst") is not None
                    source = Source(CODEX, entry.path, matched.group("thread"))
                    header = (walk.header(source, st.st_size, read)
                              if heads and not compressed else None)
                    out.append(_listed(source, "rollout", walk, st, header=header,
                                       compressed=compressed))
    return out


def _opencode_sources(database: Path, modified_since: float | None) -> Listing:
    from .opencode import Snapshot

    try:
        with Snapshot(database) as snap:
            rows = snap.sessions()
    except Unreadable as exc:
        return Listing(OPENCODE, str(database), ok=False, reason=exc.reason)
    entries = []
    for row in rows:
        if (modified_since is not None
                and (row.time_updated is None or row.time_updated < modified_since)):
            continue
        source = Source(OPENCODE, str(database), row.id,
                        row.id if row.parent_id is not None else None)
        entries.append(Listed(source=source, kind="session",
                              header=opencode_header(source, row)))
    return Listing(OPENCODE, str(database), ok=True, entries=tuple(entries))


def _grok_sources(root: Path, walk: _Walk, *, heads: bool) -> list[Listed]:
    out = []
    for group in walk.entries(root):
        if not _is_dir(group):
            continue
        for session_dir in walk.entries(Path(group.path), listed=True):
            if not (_is_dir(session_dir) and claude.SAFE_ID_RE.match(session_dir.name)):
                continue
            updates = Path(session_dir.path) / "updates.jsonl"
            try:
                st = updates.stat()
            except FileNotFoundError:
                continue
            except OSError as exc:
                walk.unreadable.append((walk.rel(updates), exc.strerror or str(exc)))
                continue
            if walk.since_ns is not None and st.st_mtime_ns < walk.since_ns:
                continue
            if session_dir.name in walk.shadow:
                walk.shadowed += 1
                continue
            walk.held.add(session_dir.name)
            summary = updates.with_name("summary.json")
            try:
                side = summary.stat()
                sidecar_stat = (side.st_dev, side.st_ino, side.st_size, side.st_mtime_ns)
            except FileNotFoundError:
                sidecar_stat = None
            except OSError as exc:
                walk.unreadable.append((walk.rel(summary), exc.strerror or str(exc)))
                sidecar_stat = None
            source = Source(GROK, str(updates), session_dir.name)
            header = walk.header(source, st.st_size, grok_header) if heads else None
            out.append(_listed(source, "main", walk, st, header=header,
                               sidecar_stat=sidecar_stat))
    return out


def _muse_sources(root: Path, walk: _Walk, *, heads: bool) -> list[Listed]:
    out = []
    for year in walk.entries(root):
        if not _is_dir(year):
            continue
        for month in walk.entries(Path(year.path), listed=True):
            if not _is_dir(month):
                continue
            for day in walk.entries(Path(month.path), listed=True):
                if not _is_dir(day):
                    continue
                for session_dir in walk.entries(Path(day.path), listed=True):
                    if not _is_dir(session_dir):
                        continue
                    path = Path(session_dir.path) / "session.jsonl"
                    try:
                        st = path.stat()
                    except FileNotFoundError:
                        continue
                    except OSError as exc:
                        walk.unreadable.append((walk.rel(path), exc.strerror or str(exc)))
                        continue
                    if walk.since_ns is not None and st.st_mtime_ns < walk.since_ns:
                        continue
                    if session_dir.name in walk.shadow:
                        walk.shadowed += 1
                        continue
                    walk.held.add(session_dir.name)
                    source = Source(MUSE, str(path), session_dir.name)
                    header = walk.header(source, st.st_size, simple_header) if heads else None
                    out.append(_listed(source, "main", walk, st, header=header))
    return out


def _antigravity_sources(root: Path, walk: _Walk, *, heads: bool) -> list[Listed]:
    out = []
    for session_dir in walk.entries(root / "brain"):
        if not _is_dir(session_dir):
            continue
        path = Path(session_dir.path) / ".system_generated" / "logs" / "transcript.jsonl"
        try:
            st = path.stat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            walk.unreadable.append((walk.rel(path), exc.strerror or str(exc)))
            continue
        if walk.since_ns is not None and st.st_mtime_ns < walk.since_ns:
            continue
        if session_dir.name in walk.shadow:
            walk.shadowed += 1
            continue
        walk.held.add(session_dir.name)
        source = Source(ANTIGRAVITY, str(path), session_dir.name)
        header = walk.header(source, st.st_size, simple_header) if heads else None
        out.append(_listed(source, "main", walk, st, header=header))
    return out


#: The source reader each harness uses; the public function owns their different call
#: signatures.
SOURCE_READERS = {CLAUDE: _claude_sources, CODEX: _codex_sources,
                  OPENCODE: _opencode_sources, MUSE: _muse_sources,
                  GROK: _grok_sources, ANTIGRAVITY: _antigravity_sources}


def sources(harness: str, *, root: str | Path | None = None,
            modified_since: float | None = None, heads: bool = True) -> Listing:
    """Every source of `harness` under one root.

    * Claude Code: each main transcript (`<project>/<session>.jsonl`), each subagent file
      (`<project>/<session>/subagents/agent-<id>.jsonl`) and each workflow agent's file
      (`.../subagents/workflows/wf_<id>/agent-<id>.jsonl`), by path.
    * Codex: each rollout (`<root>/YYYY/MM/DD/rollout-...jsonl`, compressed ones
      included and marked), by path, with the imports file read once for the listing.
    * OpenCode: one source per session row in the database, child sessions included,
      oldest change first.

    `root` is the projects root, sessions root or database; None takes the harness's
    configured or default one (raising `moxi.config.ConfigError` when the config file
    cannot be read). `modified_since` (epoch seconds) keeps only sources modified at or
    after it: a file by its mtime, an OpenCode session by its `time_updated`.

    `heads` reads each file's `Header` from its head, up to the size listed: one open per
    file. Without it a file costs one stat and the listing reads no file. An OpenCode
    session's header comes from its row either way.
    """
    _harness(harness)
    path = Path(root) if root is not None else default_root(harness)
    reader = SOURCE_READERS[harness]
    if reader is _opencode_sources:
        return _opencode_sources(path, modified_since)
    what = "projects root" if harness == CLAUDE else "sessions root"
    why = _root_unlistable(path, what)
    if why is not None:
        return Listing(harness, str(path), ok=False, reason=why)
    walk = _Walk(path, modified_since)
    imports = None
    if reader is _claude_sources:
        entries = _claude_sources(path, walk, heads=heads)
    elif reader is _codex_sources:
        imports = codex.read_imports(codex.imports_path(path))
        entries = _codex_sources(path, walk, heads=heads, imports=imports)
    elif reader in (_muse_sources, _grok_sources, _antigravity_sources):
        entries = reader(path, walk, heads=heads)
    else:  # held by the table walk test
        raise ValueError(f"{harness!r} is not a harness sessions reads")
    entries.sort(key=lambda e: e.rel_path)
    return Listing(harness, str(path), ok=True, entries=tuple(entries),
                   unreadable=tuple(walk.unreadable), imports=imports)


# --- corpus -------------------------------------------------------------------------------

def _since_of(since: Any, archive_dir: str) -> float | None:
    if not since:
        return None
    for key, value in since.items():
        if str(key) == archive_dir and value is not None:
            return float(value)
    return None


def _top(path: Path) -> tuple[bool | None, str | None]:
    """Whether `path`'s top level holds no entry, or why it can't be listed. `(None,
    None)` when it does not exist."""
    try:
        os.stat(path)
    except FileNotFoundError:
        return None, None
    except OSError as exc:
        return None, f"unreadable: {exc.strerror or exc}"
    try:
        with os.scandir(path) as it:
            return next(it, None) is None, None
    except NotADirectoryError:
        return None, "is not a directory"
    except OSError as exc:
        return None, f"unreadable: {exc.strerror or exc}"


def _list_dir(harness: str, path: Path, *, since: float | None, heads: bool,
                 imports: Any, shadow: frozenset[str], is_archive: bool) -> tuple[Listing, set[str]]:
    """One folder of a corpus, listed in this process, and the sessions it holds."""
    what = ("archive folder" if is_archive else
            "projects root" if harness == CLAUDE else "sessions root")
    empty, why = _top(path)
    if why is not None:
        return Listing(harness, str(path), ok=False, reason=f"{what} {why}",
                       is_archive=is_archive), set()
    if empty is None:
        return Listing(harness, str(path), ok=False, reason=f"{what} does not exist",
                       is_archive=is_archive, absent=True), set()
    walk = _Walk(path, since, gone_is_error=True, shadow=shadow)
    if harness == CLAUDE:
        entries = _claude_sources(path, walk, heads=heads)
    elif harness == CODEX:
        entries = _codex_sources(path, walk, heads=heads, imports=imports)
    elif harness in (MUSE, GROK, ANTIGRAVITY):
        entries = SOURCE_READERS[harness](path, walk, heads=heads)
    else:
        raise ValueError(f"{harness!r} is not a harness sessions reads")
    entries.sort(key=lambda e: e.rel_path)
    return Listing(harness, str(path), ok=True, entries=tuple(entries),
                   unreadable=tuple(walk.unreadable), imports=imports,
                   is_archive=is_archive, empty=empty, shadowed=walk.shadowed), walk.held


def corpus(harness: str, *, since: Any = None, heads: bool = True) -> tuple[Listing, ...]:
    """Every folder of `harness`: its live root, then its archive folders in the order
    sessions' config names them, one `Listing` each.

    * A later folder's listing leaves out every source whose session id an earlier folder
      holds, whatever that source's time, and counts them in its `shadowed`; such a
      session is read from the earlier folder only.
    * `since` maps a folder (its path as the listing names it, `Listing.root`) to the epoch
      seconds of its last walk: that folder lists only sources modified at or after it. A
      folder it doesn't name is listed whole. `heads` is as `sources` takes it.
    * The archive folders are tested together first (`archives.archive_answers`), at most one
      `archives.answer_wait_s` however many don't answer. One that doesn't answer is `ok=False`
      with the reason, never an empty listing. The live root is not tested.
    * A live root that does not exist is `absent` (`ok=False`), holds nothing, and the
      archive folders are listed. A live root that exists and can't be listed lists none
      of the archive folders (each `ok=False`), since which of their sessions it holds is
      not known.
    * A listing records in `unreadable`, at any depth, a directory it can't list, a file
      it can't stat or open, and an entry it listed and then found gone. `empty` marks a
      folder whose top level holds no entry at all.
    * Every Codex folder is read with the live root's imports file, Codex's own record of
      the threads it imported.
    * OpenCode has no archive folders: its one listing is `sources("opencode")`'s.

    Raises `moxi.config.ConfigError` when sessions' config cannot be read. Writes nothing
    in any folder.
    """
    _harness(harness)
    live = default_root(harness)
    if harness == OPENCODE:
        return (_opencode_sources(live, _since_of(since, str(live))),)
    asked_dirs = archives.archive_dirs(harness)
    imports = codex.read_imports(codex.imports_path(live)) if harness == CODEX else None
    first, held = _list_dir(harness, live, since=_since_of(since, str(live)),
                               heads=heads, imports=imports, shadow=frozenset(),
                               is_archive=False)
    out = [first]
    if not first.ok and not first.absent:
        why = (f"not asked: the live root {live} could not be listed, so which of this "
               "folder's sessions it holds is not known")
        out.extend(Listing(harness, archive_dir, ok=False, reason=why, is_archive=True)
                   for archive_dir in asked_dirs)
        return tuple(out)
    said = archives.archive_answers(asked_dirs) if asked_dirs else {}
    shadow = set(held)
    for archive_dir in asked_dirs:
        answer = said[archive_dir]
        if not answer.ok:
            out.append(Listing(harness, archive_dir, ok=False,
                               reason=f"archive folder offline: {answer.reason}",
                               is_archive=True))
            continue
        listing, held = _list_dir(harness, Path(archive_dir),
                                     since=_since_of(since, archive_dir), heads=heads,
                                     imports=imports, shadow=frozenset(shadow),
                                     is_archive=True)
        out.append(listing)
        shadow |= held
    return tuple(out)


# --- subagents ------------------------------------------------------------------------------

@dataclass(frozen=True)
class Subagent:
    """One subagent a listing found.

    `source` is what to read, and a read of this entry stops at `size` (None for an
    OpenCode child session). The labels: `agent_type`, `description`, `tool_use_id` (the
    parent's call that spawned it), `spawn_depth`, `parent_agent_id` (the subagent that
    spawned it, None under the main session) and `workflow_id` (a Claude workflow's
    `wf_<id>`). A Claude or OpenCode label is None where the harness did not say; a Codex
    label is `UNKNOWN` where Codex wrote nothing for it, and None where it wrote a null.
    """

    agent_id: str
    source: Source
    size: int | None = None
    agent_type: Any = None
    description: Any = None
    tool_use_id: Any = None
    spawn_depth: Any = None
    parent_agent_id: Any = None
    workflow_id: Any = None

    def as_dict(self) -> dict[str, Any]:
        """The entry as JSON-ready data: an unknown label left out and named in
        `"unknown"`."""
        out: dict[str, Any] = {"agent_id": self.agent_id, "path": self.source.path,
                               "session_id": self.source.session_id, "size": self.size}
        unknown = []
        for name in ("agent_type", "description", "tool_use_id", "spawn_depth",
                     "parent_agent_id", "workflow_id"):
            value = getattr(self, name)
            if value is UNKNOWN:
                unknown.append(name)
            else:
                out[name] = value
        if unknown:
            out["unknown"] = unknown
        return out


@dataclass(frozen=True)
class SubagentListing:
    """A session's subagents, taken once.

    `state` is `listed` (with `entries`), `none` (the place was read and holds none),
    `unreadable` (the place could not be read; `reason` says why, and it is never read as
    none) or `unsupported` (sessions cannot find this harness's subagents; `reason` says
    why). `unreadable_parts` holds `(path, reason)` for a part of the place that could not
    be read while the rest was: a Claude directory that could not be listed, or a Codex
    child thread the parent names whose rollout could not be found or read (its thread id
    in place of a path). `header` is the parent's OpenCode header, read in the same
    snapshot as the listing, else None. Iterating gives the entries.
    """

    source: Source
    state: str
    reason: str | None = None
    entries: tuple[Subagent, ...] = ()
    unreadable_parts: tuple[tuple[str, str], ...] = ()
    header: Header | None = field(default=None, compare=False)

    def __iter__(self) -> Iterator[Subagent]:
        return iter(self.entries)

    def __len__(self) -> int:
        return len(self.entries)

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"harness": self.source.harness,
                               "session_id": self.source.session_id,
                               "agent_id": self.source.agent_id, "state": self.state,
                               "entries": [entry.as_dict() for entry in self.entries]}
        if self.reason is not None:
            out["reason"] = self.reason
        if self.unreadable_parts:
            out["unreadable_parts"] = [list(part) for part in self.unreadable_parts]
        return out


def _claude_subagents(source: Source) -> SubagentListing:
    parent = Path(source.path)
    if source.agent_id is not None:
        # A subagent's own file sits in its session's `subagents/` (or a workflow's
        # directory under it): its children are listed beside it, by parent.
        subagents_dir = parent.parent
        if WORKFLOW_DIR.match(subagents_dir.name):
            subagents_dir = subagents_dir.parent.parent
        session_dir = subagents_dir.parent
    else:
        session_dir = parent.with_suffix("")
        subagents_dir = session_dir / "subagents"
    try:
        os.stat(parent)
    except OSError as exc:
        return SubagentListing(source, UNREADABLE,
                               f"the transcript cannot be read: {exc.strerror or exc}")
    try:
        top = sorted(os.scandir(subagents_dir), key=lambda e: e.name)
    except (FileNotFoundError, NotADirectoryError):
        return SubagentListing(source, NONE)
    except OSError as exc:
        return SubagentListing(source, UNREADABLE,
                               f"{subagents_dir} cannot be listed: {exc.strerror or exc}")
    session_id = source.session_id or session_dir.name
    walk = _Walk(session_dir, None)
    found: list[Listed] = []
    for entry in top:
        matched = AGENT_FILE.match(entry.name)
        if matched and _is_file(entry):
            st = walk.stat(entry)
            if st is not None:
                found.append(_listed(Source(CLAUDE, entry.path, session_id,
                                            matched.group(1)), "subagent", walk, st))
    for run in walk.entries(subagents_dir / "workflows"):
        if WORKFLOW_DIR.match(run.name) and _is_dir(run):
            found.extend(_claude_agents(walk, Path(run.path), session_id, run.name, heads=False))
    entries = []
    for item in found:
        labels = sidecar_labels(item.source.path)
        if source.agent_id is not None and labels["parent_agent_id"] != source.agent_id:
            continue
        entries.append(Subagent(agent_id=item.source.agent_id, source=item.source,
                                size=item.size, **labels))
    entries.sort(key=lambda e: e.source.path)
    parts = tuple(walk.unreadable)
    if entries:
        return SubagentListing(source, LISTED, entries=tuple(entries),
                               unreadable_parts=parts)
    if parts:
        return SubagentListing(source, UNREADABLE,
                               "; ".join(f"{path} cannot be listed: {why}"
                                         for path, why in parts),
                               unreadable_parts=parts)
    return SubagentListing(source, NONE)


def _opencode_subagents(source: Source) -> SubagentListing:
    from .opencode import Snapshot

    if source.session_id is None:
        raise ValueError("an OpenCode source names its session to list its subagents")
    try:
        with Snapshot(source.path) as snap:
            row = snap.session(source.session_id)
            children = snap.children(source.session_id)
    except Unreadable as exc:
        return SubagentListing(source, UNREADABLE, exc.reason)
    header = opencode_header(source, row)
    if not children:
        return SubagentListing(source, NONE, header=header)
    entries = tuple(
        Subagent(agent_id=child.agent_id,
                 source=Source(OPENCODE, source.path, child.session_id, child.agent_id),
                 agent_type=child.agent_type, description=child.description,
                 tool_use_id=child.tool_use_id, spawn_depth=child.spawn_depth,
                 parent_agent_id=child.parent_agent_id)
        for child in children)
    return SubagentListing(source, LISTED, entries=entries, header=header)


def _codex_child(child: codex.Spawned, root: Path | None,
                 parent_agent_id: Any) -> tuple[Subagent | None, str | None]:
    """One named child's entry, or why it has none."""
    if root is None:
        return None, "the parent rollout sits under no sessions root"
    probe = find(CODEX, child.thread_id, root=root).probes[0]
    if not probe.hit:
        return None, f"its rollout is not under {root}: {probe.outcome}"
    hit = next((h for h in probe.hits if not h.compressed), probe.hits[0])
    try:
        size = os.stat(hit.source.path).st_size
    except OSError as exc:
        return None, f"its rollout cannot be read: {exc.strerror or exc}"
    link: Any = UNKNOWN
    if not hit.compressed:
        try:
            with open(hit.source.path, "rb") as fh:
                meta = codex_head(fh, size).meta
        except OSError:
            meta = None
        if meta is not None:
            link = codex.spawn_link(meta) or UNKNOWN
    agent_path = child.agent_path
    if agent_path is UNKNOWN and link is not UNKNOWN:
        agent_path = link.agent_path
    depth = UNKNOWN
    if link is not UNKNOWN and isinstance(link.depth, int) and not isinstance(
            link.depth, bool):
        depth = link.depth
    source = Source(CODEX, hit.source.path, hit.source.session_id, hit.source.session_id)
    return Subagent(agent_id=hit.source.session_id, source=source, size=size,
                    agent_type=link.agent_role if link is not UNKNOWN else UNKNOWN,
                    description=agent_path, tool_use_id=child.call_id,
                    spawn_depth=depth, parent_agent_id=parent_agent_id), None


def _codex_subagents(source: Source, bound: int | None) -> SubagentListing:
    if source.path.endswith(".zst"):
        return SubagentListing(source, UNREADABLE,
                               "the rollout is compressed, and sessions reads no zstd")
    try:
        spawns = codex.read_spawns(source.path, thread_id=source.session_id, end=bound)
    except OSError as exc:
        return SubagentListing(source, UNREADABLE,
                               f"the rollout cannot be read: {exc.strerror or exc}")
    if not spawns.children:
        if spawns.unread_spelling is not None:
            return SubagentListing(
                source, UNREADABLE,
                f"the rollout holds {spawns.unread_spelling} but no `{codex.SPAWN_ITEM}` "
                "item naming a child thread; that spawn spelling is not one sessions reads")
        return SubagentListing(source, NONE)
    # A child of a spawned thread names that thread as the agent that spawned it; a child
    # of a main thread names none. With no line 1, which of the two is not known.
    parent_agent_id: Any = UNKNOWN
    if spawns.meta is not None:
        thread = source.session_id or spawns.meta.get("id")
        parent_agent_id = thread if codex.spawn_link(spawns.meta) is not None else None
    root = sessions_root_of(source.path)
    entries = []
    parts = []
    for child in spawns.children:
        entry, why = _codex_child(child, root, parent_agent_id)
        if entry is not None:
            entries.append(entry)
        else:
            parts.append((child.thread_id, why))
    if entries:
        return SubagentListing(source, LISTED, entries=tuple(entries),
                               unreadable_parts=tuple(parts))
    return SubagentListing(source, UNREADABLE,
                           "; ".join(f"child thread {thread}: {why}"
                                     for thread, why in parts),
                           unreadable_parts=tuple(parts))


def _no_subagents(source: Source) -> SubagentListing:
    from moxi.harnesses import display_name

    return SubagentListing(source, UNSUPPORTED,
                           f"no {display_name(source.harness)} subagent folder is read")


def subagents(source: Any) -> SubagentListing:
    """The subagents of the session `source` names (a `Source` or a listing entry).

    * Claude Code: the agent files under `<project>/<session>/subagents/` and its
      workflows' directories, each labelled from its `agent-<id>.meta.json` sidecar. A
      sidecar that cannot be read costs its labels, not the entry. No `subagents`
      directory beside a readable transcript is `none`; so is a transcript written before
      subagents had files of their own, whose subagents' lines are in the transcript,
      marked sidechain. For a subagent's own file, the listing holds the subagents it
      spawned (by their sidecars' parent).
    * Codex: the child threads the rollout's spawn items name (`codex.read_spawns`),
      each found by its thread id under the rollout's own sessions root, with no walk,
      and labelled from the spawn items and the child's line 1. A child named but not
      found is named in `unreadable_parts`. A rollout that holds a `spawn_agent` call
      or a `sub_agent_activity` event but no spawn item naming a child is `unreadable`,
      not `none`. For a spawned thread's own rollout, the listing holds the threads it
      spawned.
    * OpenCode: the session's child sessions, read in one snapshot with its row.

    How deep a listing goes differs by harness. Claude Code's listing of a session holds
    every agent of the session, one a subagent spawned included. A Codex listing, like
    OpenCode's, holds the direct children only; a nested spawn is listed by calling
    `subagents()` on the child's entry, so a caller that wants the whole tree recurses.

    Never raises for what the place holds or whether it can be read. Raises ValueError for
    something that is not a source, or an OpenCode source that names no session.
    """
    source, bound = unpack(source)
    reader = SUBAGENT_READERS[source.harness]
    if reader is _codex_subagents:
        return reader(source, bound)
    return reader(source)


#: The subagent reader each harness uses.
SUBAGENT_READERS = {CLAUDE: _claude_subagents, CODEX: _codex_subagents,
                    OPENCODE: _opencode_subagents, MUSE: _no_subagents,
                    GROK: _no_subagents, ANTIGRAVITY: _no_subagents}


__all__ = ["find", "sources", "corpus", "subagents", "Found", "Probe", "Hit", "Listing", "Listed",
           "SubagentListing", "Subagent", "HIT", "MISS", "UNREADABLE", "REFUSED", "LISTED",
           "NONE", "UNSUPPORTED", "GONE"]
