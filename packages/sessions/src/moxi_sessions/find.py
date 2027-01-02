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
asked for the session's row. With no root it asks every non-archive root in order: the
reading process's root, then every configured account in the core `accounts` list, then
for Claude each Cowork root and the store of pulled cloud sessions (`cloud.store_root()`),
then the upload store. Unless the caller
asks for archives by name, `include_archives=True` asks those roots, then each archive
folder of the harness in order (`moxi_sessions.archives`), testing those folders together
first, once, only when no non-archive root holds the session. A folder that doesn't
answer is `unreadable: <why>`, never `miss`, and `Found.unknown` says the session may be
there.

**`corpus(harness, *, since=None, heads=True)`** lists every folder of a harness, its live
roots, for Claude its Cowork roots and the cloud store, and then its archive folders in
order, one `Listing` each. A later folder's listing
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
harness's subagents, with the reason: Pi). A
listing says nothing about whether a subagent is still running.

**A Copilot helper** has no file of its own: its lines are in its session's file, so its
source is that file with its `agentId` as `agent_id`. `sources`, `find` and `corpus` give
a Copilot session's main source only; `subagents` lists its helpers.

A listing entry from `sources` or `subagents` carries the file's size when it was listed;
a read of the entry stops there, so the listing and the records read under it agree.

**A pull's copy.** In every Claude Code folder, a transcript whose head names the cloud
pull folder as its `cwd` (`cloud.is_pull_cwd`) is a pull's copy of a cloud session and no
session at all: no probe finds it and no listing lists it or its subagents' files. A
listing that reads heads tests the `cwd` its header read; one that reads none opens the
head of a transcript only in a project folder whose name can be the pull folder's.

Each root is the one the caller hands in, else the harness's configured or default root
(`source.root`) followed by every configured root from the core `accounts` list, and with
`include_archives` or `corpus` the archive folders sessions' config names. No search
reaches a root its caller did not give or configure. Nothing here writes in any root; an
archive folder is opened read only, as a live root is.

**Through a cut list.** While sessions' config names a cut list (`cut_list`), `find`,
`sources`, `corpus` and `subagents` answer from it alone, and walk no folder: their roots
are its folders (kind `cut`), each entry is listed with its byte as its size, so a read
of it stops there, and a hit carries its byte as `Hit.size`. An entry is listed or found
only while it checks out (`source.check_cut`), from its live file or else its archive
copy, an archive folder tested before anything in it is opened; one that doesn't is
named in `unreadable` (a probe's `unreadable: <why>`), never read whole. A root handed in
that is none of the list's folders is refused, and so is a harness the list leaves out.
A listed file's `mtime_ns` is never later than the list's moment.
"""

from __future__ import annotations

import os
import re
import stat as stat_mod
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from moxi.archives import WAIT_S, first_holding
from moxi.config import ConfigError

from . import antigravity, archives, chat, claude, cloud, codex, copilot, cowork, grok, muse, pi
from .errors import Unreadable
from .shape import (ANTIGRAVITY, CHAT, CLAUDE, CODEX, COPILOT, GROK, HARNESSES, MUSE, OPENCODE,
                    PI, UNKNOWN)
from .source import (ARCHIVE, CLOUD, COWORK, CUT, LIVE, UPLOADED, WORKFLOW_DIR, ConfiguredCut, HarnessRoot,
                     Header, Source, check_cut, claude_header, codex_head, codex_header,
                     chat_header, configured_cut, copilot_header, grok_header, muse_header,
                     opencode_header, pi_header,
                     plain_unpack, root as default_root, root_kind,
                     roots as harness_roots, sessions_root_of, sidecar_labels,
                     simple_header)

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


def _roots(harness: str, root: Any) -> list[HarnessRoot]:
    """The non-archive roots to ask, in order: `root` as given (one path or several,
    each read by its kind in `roots(harness)` when it matches one, else `live`), or every
    non-archive root of `harness`."""
    if root is None:
        return [hr for hr in harness_roots(harness) if hr.held_in != ARCHIVE]
    items = [root] if isinstance(root, (str, os.PathLike, HarnessRoot)) else list(root)
    out: list[HarnessRoot] = []
    for item in items:
        if isinstance(item, HarnessRoot):
            out.append(item)
        else:
            path = Path(item)
            out.append(HarnessRoot(path, root_kind(harness, path)))
    return out


def _harness(harness: str) -> str:
    if harness not in HARNESSES:
        raise ValueError(f"{harness!r} is not a harness sessions reads")
    return harness


# --- find ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Hit:
    """One source a probe found: its `Source`, whether it is a compressed Codex rollout,
    which sessions does not read, and `size`, the byte a read of it stops at: a cut-list
    entry's byte, else None (the file's size when it is read)."""

    source: Source
    compressed: bool = False
    size: int | None = None

    def as_dict(self) -> dict[str, Any]:
        out = {"path": self.source.path, "session_id": self.source.session_id,
               "agent_id": self.source.agent_id, "compressed": self.compressed}
        if self.size is not None:
            out["size"] = self.size
        return out


@dataclass(frozen=True)
class Probe:
    """One root, asked once for one session, and what asking said. `outcome` is `hit`,
    `miss`, `unreadable: <why>` or `refused: <why>`; `hits` holds what a hit found;
    `held_in` is the root's kind."""

    root: str
    outcome: str
    hits: tuple[Hit, ...] = ()
    held_in: str = LIVE

    @property
    def hit(self) -> bool:
        return self.outcome == HIT

    def as_dict(self) -> dict[str, Any]:
        return {"root": self.root, "outcome": self.outcome, "held_in": self.held_in,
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
    def held_in(self) -> str | None:
        for probe in self.probes:
            if probe.hit:
                return probe.held_in
        return None

    @property
    def found(self) -> bool:
        return bool(self.hits)

    @property
    def unknown(self) -> bool:
        return not self.found and any(probe.outcome.startswith(UNREADABLE)
                                      for probe in self.probes)

    def as_dict(self) -> dict[str, Any]:
        return {"harness": self.harness, "session_id": self.session_id,
                "found": self.found, "unknown": self.unknown, "held_in": self.held_in,
                "hits": [hit.as_dict() for hit in self.hits],
                "probes": [probe.as_dict() for probe in self.probes]}


def _refused(session_id: Any) -> str | None:
    if not isinstance(session_id, str) or not claude.SAFE_ID_RE.fullmatch(session_id):
        return (f"{REFUSED}: {session_id!r} is not a session id the search looks up")
    return None


def _probe_chat(root: Path, session_id: str, *, held_in: str = UPLOADED) -> Probe:
    app, _, one = session_id.partition(":")
    try:
        if one:
            paths = (root / app / f"{one}.jsonl",)
        else:
            paths = tuple(path / f"{session_id}.jsonl" for path in root.iterdir()
                          if chat.NAME_RE.fullmatch(path.name) and not path.is_symlink()
                          and path.is_dir())
        hits = tuple(Hit(Source(CHAT, str(path), key)) for path in paths
                     if (key := chat.key_of(path.parent.name, path.name)) is not None
                     and not path.parent.is_symlink() and not path.is_symlink() and path.is_file())
    except FileNotFoundError:
        return Probe(str(root), MISS, held_in=held_in)
    except OSError as exc:
        return Probe(str(root), f"{UNREADABLE}: {exc.strerror or exc}", held_in=held_in)
    if len(hits) > 1:
        keys = ", ".join(sorted(hit.source.session_id for hit in hits))
        return Probe(str(root), f"{REFUSED}: name the chat as {keys}", held_in=held_in)
    return Probe(str(root), HIT if hits else MISS, hits, held_in=held_in)


def _probe_claude(root: Path, session_id: str, *, held_in: str = LIVE) -> Probe:
    probe = claude.probe_root(root, session_id, keep=held_in != ARCHIVE)
    if not probe.hit:
        return Probe(probe.root, probe.outcome, held_in=held_in)
    return Probe(probe.root, HIT, (Hit(Source(CLAUDE, probe.path, session_id)),),
                 held_in=held_in)


def _probe_cowork(root: Path, session_id: str) -> Probe:
    why = _root_unlistable(root, "Cowork root")
    if why is not None:
        return Probe(str(root), f"{UNREADABLE}: {why}", held_in=COWORK)

    def scan(target_dir: Path, *, listed: bool = False) -> list[os.DirEntry]:
        try:
            with os.scandir(target_dir) as it:
                return sorted(it, key=lambda e: e.name)
        except OSError:
            return []

    local_dirs = list(cowork.iter_local_dirs(root, scan))
    # First probe every local_*/.claude/projects: a transcript shadows an audit log.
    for local_dir in local_dirs:
        projects_dir = local_dir / ".claude" / "projects"
        if projects_dir.is_dir():
            probe = claude.probe_root(projects_dir, session_id)
            if probe.hit and probe.path is not None:
                return Probe(str(root), HIT, (Hit(Source(CLAUDE, probe.path, session_id)),),
                             held_in=COWORK)
    # Only when no transcript holds the session, check each local_*/audit.jsonl by head.
    for local_dir in local_dirs:
        audit_path = local_dir / cowork.AUDIT_NAME
        if audit_path.is_file():
            sid, _why = cowork.audit_session_id(audit_path)
            if sid == session_id:
                return Probe(str(root), HIT, (Hit(Source(CLAUDE, str(audit_path), session_id)),),
                             held_in=COWORK)
    return Probe(str(root), MISS, held_in=COWORK)


def _probe_codex(root: Path, thread_id: str, *, held_in: str = LIVE) -> Probe:
    try:
        # Codex writes thread ids in lower case, in names and lines alike.
        paths = codex.find_rollout(root, thread_id.lower())
    except OSError as exc:
        return Probe(str(root), f"{UNREADABLE}: {exc.strerror or exc}", held_in=held_in)
    if not paths:
        return Probe(str(root), MISS, held_in=held_in)
    hits = []
    for path in paths:
        match = codex.NAME_RE.match(path.name)
        hits.append(Hit(Source(CODEX, str(path), match.group("thread")),
                        compressed=match.group("zst") is not None))
    return Probe(str(root), HIT, tuple(hits), held_in=held_in)


def _probe_opencode(database: Path, session_id: str, *, held_in: str = LIVE) -> Probe:
    from .opencode import MissingSession, Snapshot

    try:
        with Snapshot(database) as snap:
            row = snap.session(session_id)
    except MissingSession:
        return Probe(str(database), MISS, held_in=held_in)
    except Unreadable as exc:
        return Probe(str(database), f"{UNREADABLE}: {exc.reason}", held_in=held_in)
    agent_id = row.id if row.parent_id is not None else None
    return Probe(str(database), HIT,
                 (Hit(Source(OPENCODE, str(database), row.id, agent_id)),),
                 held_in=held_in)


def _probe_grok(root: Path, session_id: str, *, held_in: str = LIVE) -> Probe:
    try:
        paths = sorted(path for group in root.iterdir() if group.is_dir()
                       if (path := group / session_id / "updates.jsonl").is_file())
    except OSError as exc:
        return Probe(str(root), f"{UNREADABLE}: {exc.strerror or exc}", held_in=held_in)
    if not paths:
        return Probe(str(root), MISS, held_in=held_in)
    return Probe(str(root), HIT, tuple(Hit(Source(GROK, str(path), session_id))
                                       for path in paths), held_in=held_in)


def _probe_muse(root: Path, session_id: str, *, held_in: str = LIVE) -> Probe:
    try:
        paths = sorted(path for path in root.glob(f"*/*/*/{session_id}/session.jsonl")
                       if path.is_file())
    except OSError as exc:
        return Probe(str(root), f"{UNREADABLE}: {exc.strerror or exc}", held_in=held_in)
    hits = tuple(Hit(Source(MUSE, str(path), session_id)) for path in paths)
    return Probe(str(root), HIT if hits else MISS, hits, held_in=held_in)


def _probe_antigravity(root: Path, session_id: str, *, held_in: str = LIVE) -> Probe:
    path = root / "brain" / session_id / ".system_generated" / "logs" / "transcript.jsonl"
    try:
        found = path.is_file()
    except OSError as exc:
        return Probe(str(root), f"{UNREADABLE}: {exc.strerror or exc}", held_in=held_in)
    hits = (Hit(Source(ANTIGRAVITY, str(path), session_id)),) if found else ()
    return Probe(str(root), HIT if found else MISS, hits, held_in=held_in)


def _probe_pi(root: Path, session_id: str, *, held_in: str = LIVE) -> Probe:
    """Pi's session file for `session_id` in either of its layouts: under a `--<cwd>--`
    folder of the root, or flat in it."""
    try:
        paths = sorted(path for pattern in (f"--*--/*_{session_id}.jsonl",
                                            f"*_{session_id}.jsonl")
                       for path in root.glob(pattern)
                       if pi.session_id_of(path) == session_id and path.is_file())
    except OSError as exc:
        return Probe(str(root), f"{UNREADABLE}: {exc.strerror or exc}", held_in=held_in)
    hits = tuple(Hit(Source(PI, str(path), session_id)) for path in paths)
    return Probe(str(root), HIT if hits else MISS, hits, held_in=held_in)


def _probe_copilot(root: Path, session_id: str, *, held_in: str = LIVE) -> Probe:
    """Copilot's `<session id>/events.jsonl` under the root; a session folder with no such
    file yet (Copilot writes it at its first flush) is a miss."""
    path = root / session_id / copilot.EVENTS_FILE
    try:
        found = path.is_file()
    except OSError as exc:
        return Probe(str(root), f"{UNREADABLE}: {exc.strerror or exc}", held_in=held_in)
    hits = (Hit(Source(COPILOT, str(path), session_id)),) if found else ()
    return Probe(str(root), HIT if found else MISS, hits, held_in=held_in)


_PROBES = {CHAT: _probe_chat, CLAUDE: _probe_claude, CODEX: _probe_codex, OPENCODE: _probe_opencode,
           MUSE: _probe_muse, GROK: _probe_grok, ANTIGRAVITY: _probe_antigravity,
           PI: _probe_pi, COPILOT: _probe_copilot}


def _probe_one(harness: str, target: HarnessRoot, session_id: str) -> Probe:
    if harness == CLAUDE and target.held_in == COWORK:
        return _probe_cowork(target.path, session_id)
    return _PROBES[harness](target.path, session_id, held_in=target.held_in)


def find(harness: str, session_id: str, *, root: Any = None,
         include_archives: bool = False) -> Found:
    """Where `harness` keeps `session_id`'s records.

    `root` is one root or several, asked in order until one holds the session; a path
    that matches one of `roots(harness)` is read by that root's kind, and any other path
    as a plain harness root. None asks every non-archive root of `harness` (`roots()`),
    raising `moxi.config.ConfigError` when the config file cannot be read. Never raises
    for what a root holds or whether it can be read: each is a probe's outcome.

    `include_archives` (with no `root`) asks the harness's archive folders after the
    non-archive roots, in config order, when none of them holds the session, by the core's
    ordered walk (`moxi.archives.first_holding`): those folders are tested together first,
    one wait of at most `archives.answer_wait_s`; a folder that doesn't answer is probed as
    `unreadable: <why>`, and the search goes on to the next. Without it no archive folder
    is asked and no test starts. Raises ValueError when `root` is given too.

    While a cut list is configured, the roots asked are its folders, or those handed in
    (one that is none of them is refused), and a hit is its entries for the session with
    their bytes; `include_archives` asks nothing more, since the list's folders are all
    its roots. Raises `moxi.config.ConfigError` when the list can't be read.
    """
    _harness(harness)
    if include_archives and root is not None:
        raise ValueError("find takes a root or include_archives, not both")
    cut = configured_cut()
    if cut is not None:
        return _find_cut(cut, harness, session_id, root)
    targets = _roots(harness, root)
    why = None if harness == CHAT and chat.valid_key(session_id) else _refused(session_id)
    if why is not None:
        return Found(harness, str(session_id),
                     tuple(Probe(str(hr.path), why, held_in=hr.held_in) for hr in targets))
    asked_dirs = archives.archive_dirs(harness) if include_archives else ()
    # first_holding asks every live folder in order before any archive folder, so the
    # live calls take `targets` one by one, each read by its own kind.
    pending = iter(targets)

    def ask(location_dir: str) -> tuple[bool, Probe]:
        target = next(pending, None) or HarnessRoot(Path(location_dir), ARCHIVE)
        probe = _probe_one(harness, target, session_id)
        return probe.hit, probe

    holding = first_holding(
        [str(target.path) for target in targets], asked_dirs, ask,
        wait_s=archives.configured_wait_s() if asked_dirs else WAIT_S)
    probes = [look.value if look.answer is None or look.answer.ok
              else Probe(look.location_dir, f"{UNREADABLE}: {look.answer.reason}",
                         held_in=ARCHIVE)
              for look in holding.looks]
    return Found(harness, session_id, tuple(probes))


def _cut_targets(cut: ConfiguredCut, harness: str, root: Any) -> list[HarnessRoot]:
    """The cut roots to ask: `root` as given, each as the list's folder it names (or as a
    plain root when it names none), or every folder of the list for `harness`."""
    if root is None:
        return list(cut.roots(harness))
    items = [root] if isinstance(root, (str, os.PathLike, HarnessRoot)) else list(root)
    out = []
    for item in items:
        path = item.path if isinstance(item, HarnessRoot) else Path(item)
        out.append(cut.root_of(harness, path) or HarnessRoot(path, LIVE))
    return out


def _cut_refusal(cut: ConfiguredCut, harness: str, root: HarnessRoot) -> str:
    if harness in cut.left_out:
        return (f"no {harness} session is among those shown here: only the sessions "
                f"listed in {cut.path} are read, and it lists none of {harness}")
    return cut.not_held(f"the folder {root.path}")


def _find_cut(cut: ConfiguredCut, harness: str, session_id: str, root: Any) -> Found:
    """`find` through the cut list: each root asked in turn, up to the first whose
    entries hold the session."""
    targets = _cut_targets(cut, harness, root)
    why = _refused(session_id)
    probes = []
    for target in targets:
        if why is not None:
            probes.append(Probe(str(target.path), why, held_in=target.held_in))
            continue
        if target.held_in != CUT:
            probes.append(Probe(str(target.path),
                                f"{REFUSED}: {_cut_refusal(cut, harness, target)}",
                                held_in=target.held_in))
            continue
        wanted = session_id.lower()
        mains = [entry for entry in cut.listed(harness, target.path)
                 if entry.role == "main" and entry.agent is None
                 and entry.session.lower() == wanted]
        if not mains:
            probes.append(Probe(str(target.path), MISS, held_in=CUT))
            continue
        checks = check_cut(mains)
        hits = tuple(Hit(Source(harness, checks[e].path, e.session), size=e.byte)
                     for e in mains if checks[e].reason is None)
        if hits:
            probes.append(Probe(str(target.path), HIT, hits, held_in=CUT))
        else:
            reasons = "; ".join(dict.fromkeys(checks[e].reason for e in mains))
            probes.append(Probe(str(target.path), f"{UNREADABLE}: {reasons}", held_in=CUT))
        break
    return Found(harness, str(session_id), tuple(probes))


# --- sources --------------------------------------------------------------------------------

@dataclass(frozen=True)
class Listed:
    """One source a listing found.

    * `source`: the `Source` to read. A read of this entry stops at `size`.
    * `kind`: `main` or `subagent` for Claude Code (a workflow agent is a `subagent` with
      a `workflow_id`) and for Antigravity, `rollout` for Codex, `session` for OpenCode,
      `main` for the rest.
    * `rel_path`: the file's path under the root, with `/` between parts; None for an
      OpenCode session.
    * `size`, `mtime_ns`, `dev`, `ino`: the file's reuse keys, from the one stat the
      listing took; None for an OpenCode session, whose rows a cursor follows instead.
    * `compressed`: a compressed Codex rollout (`.jsonl.zst`), which sessions does not
      read.
    * `workflow_id`: a Claude workflow agent's `wf_<id>` directory, else None.
    * `parent_id`: for an Antigravity `subagent`, the conversation whose tracking file
      names it; for a Grok Build `subagent`, the session whose `subagents` folder ties
      it; for a Muse Code `subagent`, the session whose file binds it; else None.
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
    parent_id: str | None = None
    not_downloaded: bool = False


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
    held_in: str = LIVE

    def __post_init__(self) -> None:
        if self.is_archive and self.held_in == LIVE:
            object.__setattr__(self, "held_in", ARCHIVE)
        else:
            object.__setattr__(self, "is_archive", self.held_in == ARCHIVE)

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
                 gone_is_error: bool = False, shadow: frozenset[str] = frozenset(),
                 file_is_offline: Callable[[os.stat_result], bool] | None = None,
                 on_progress: Callable[[], None] | None = None):
        self.root = root
        self.since_ns = (None if modified_since is None
                         else int(modified_since * 1_000_000_000))
        self.unreadable: list[tuple[str, str]] = []
        self.gone_is_error = gone_is_error
        self.shadow = shadow
        self.held: set[str] = set()
        self.shadowed_ids: set[str] = set()
        self.shadowed = 0
        self.pull_cwds: dict[str, bool] = {}
        self.file_is_offline = file_is_offline
        self.on_progress = on_progress

    def rel(self, path: str | Path) -> str:
        return Path(path).relative_to(self.root).as_posix()

    def _gone(self, path: str | Path) -> None:
        if self.gone_is_error:
            self.unreadable.append((self.rel(path), GONE))

    def entries(self, target_dir: Path, *, listed: bool = False) -> list[os.DirEntry]:
        """`target_dir`'s entries by name, or none when it cannot be listed (noted). A
        directory that isn't there is noted only when it was `listed` (an entry of a
        listing, not a place looked in by name) and gone counts as an error."""
        if self.on_progress is not None:
            self.on_progress()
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
                self.shadowed_ids.add(session_id)
                return None
            self.held.add(session_id)
        try:
            # On Windows a listing's stat leaves `st_dev` and `st_ino` at 0, so the file's
            # identity would never match the one a read takes from its handle.
            # The index uses directory-entry metadata on Windows too, so a cloud file
            # can be classified without opening a handle to it.
            st = (os.stat(entry.path) if os.name == "nt" and self.file_is_offline is None
                  else entry.stat())
        except FileNotFoundError:
            self._gone(entry.path)
            return None
        except OSError as exc:
            self.unreadable.append((self.rel(entry.path), exc.strerror or str(exc)))
            return None
        if self.since_ns is not None and st.st_mtime_ns < self.since_ns:
            return None
        return st

    def is_dir(self, entry: os.DirEntry) -> bool:
        if self.file_is_offline is None:
            return _is_dir(entry)
        try:
            return entry.is_dir()
        except OSError as exc:
            self.unreadable.append((self.rel(entry.path), exc.strerror or str(exc)))
            return False

    def file_stat(self, entry: os.DirEntry, session_id: str) -> os.stat_result | None:
        if self.file_is_offline is None:
            return self.stat(entry, session_id) if _is_file(entry) else None
        if self.on_progress is not None:
            self.on_progress()
        st = self.stat(entry, session_id)
        return st if st is not None and stat_mod.S_ISREG(st.st_mode) else None

    def pulled(self, source: Source, header: Header | None, *, may_hold: bool) -> bool:
        """Whether the main transcript `source` is a pull's copy: the first `cwd` its head
        names is the pull folder (`cloud.is_pull_cwd`). The cwd comes from `header` when
        the listing read it; else, only in a project folder that `may_hold` a copy, from
        the file's head read now (`cloud.head_cwd`). Each cwd is compared once a walk."""
        if header is not None:
            cwd = header.cwd
        elif may_hold:
            cwd = cloud.head_cwd(source.path)
        else:
            return False
        if not isinstance(cwd, str):
            return False
        known = self.pull_cwds.get(cwd)
        if known is None:
            known = self.pull_cwds[cwd] = cloud.is_pull_cwd(cwd)
        return known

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
                  header=header, not_downloaded=(walk.file_is_offline(st)
                                                 if walk.file_is_offline else False),
                  **more)


def _claude_agents(walk: _Walk, agents_dir: Path, session_id: str,
                   workflow_id: str | None, *, heads: bool,
                   listed: bool = False) -> Iterator[Listed]:
    yield from _claude_agent_entries(walk, walk.entries(agents_dir, listed=listed),
                                     session_id, workflow_id, heads=heads)


def _claude_agent_entries(walk: _Walk, entries: list[os.DirEntry], session_id: str,
                          workflow_id: str | None, *, heads: bool) -> Iterator[Listed]:
    for entry in entries:
        matched = AGENT_FILE.match(entry.name)
        if not matched:
            continue
        st = walk.file_stat(entry, session_id)
        if st is None:
            continue
        source = Source(CLAUDE, entry.path, session_id, matched.group(1))
        header = walk.header(source, st.st_size, claude_header) if heads else None
        yield _listed(source, "subagent", walk, st, header=header,
                      workflow_id=workflow_id)


def _indexed_claude_agents(walk: _Walk, session_dir: os.DirEntry) -> Iterator[Listed]:
    """List a session's subagents and workflows, remembering any listed part that goes away."""
    entries = walk.entries(Path(session_dir.path), listed=True)
    for agents in entries:
        if agents.name != "subagents" or not walk.is_dir(agents):
            continue
        parts = walk.entries(Path(agents.path), listed=True)
        yield from _claude_agent_entries(walk, parts, session_dir.name, None, heads=False)
        for workflows in parts:
            if workflows.name != "workflows" or not walk.is_dir(workflows):
                continue
            for run in walk.entries(Path(workflows.path), listed=True):
                if WORKFLOW_DIR.match(run.name) and walk.is_dir(run):
                    yield from _claude_agents(walk, Path(run.path), session_dir.name,
                                              run.name, heads=False, listed=True)


def _claude_sources(root: Path, walk: _Walk, *, heads: bool) -> list[Listed]:
    """Every main transcript and subagent file under a projects root, but a pull's copy of
    a cloud session and its subagents' files. The index classifies copies after listing,
    using the head it reads or already has."""
    out: list[Listed] = []
    indexing = walk.file_is_offline is not None
    for project in walk.entries(root, listed=indexing):
        if not walk.is_dir(project):
            continue
        may_hold = cloud.may_hold_pull_copies(project.name)
        found: list[Listed] = []
        copies: set[str] = set()
        for entry in walk.entries(Path(project.path), listed=True):
            matched = SESSION_FILE.match(entry.name)
            if matched:
                st = walk.file_stat(entry, matched.group(1))
                if st is None:
                    continue
                source = Source(CLAUDE, entry.path, matched.group(1))
                header = walk.header(source, st.st_size, claude_header) if heads else None
                if not indexing and walk.pulled(source, header, may_hold=may_hold):
                    copies.add(matched.group(1))
                    continue
                found.append(_listed(source, "main", walk, st, header=header))
                continue
            if not (SESSION_DIR.match(entry.name) and walk.is_dir(entry)):
                continue
            if indexing:
                found.extend(_indexed_claude_agents(walk, entry))
                continue
            subagents = Path(entry.path) / "subagents"
            found.extend(_claude_agents(walk, subagents, entry.name, None, heads=heads))
            for run in walk.entries(subagents / "workflows"):
                if WORKFLOW_DIR.match(run.name) and _is_dir(run):
                    found.extend(_claude_agents(walk, Path(run.path), entry.name, run.name,
                                                heads=heads, listed=True))
        out.extend(listed for listed in found if listed.source.session_id not in copies)
    return out


def _codex_sources(root: Path, walk: _Walk, *, heads: bool,
                   imports: codex.Imports) -> list[Listed]:
    out: list[Listed] = []

    def read(source: Source, handle, size: int) -> Header:
        return codex_header(source, codex_head(handle, size), imports)

    for year in walk.entries(root, listed=walk.file_is_offline is not None):
        if not walk.is_dir(year):
            continue
        for month in walk.entries(Path(year.path), listed=True):
            if not walk.is_dir(month):
                continue
            for day in walk.entries(Path(month.path), listed=True):
                if not walk.is_dir(day):
                    continue
                for entry in walk.entries(Path(day.path), listed=True):
                    matched = codex.NAME_RE.match(entry.name)
                    if not matched:
                        continue
                    st = walk.file_stat(entry, matched.group("thread").lower())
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
    """Each session's `updates.jsonl`: a `subagent` when a session this walk found (its
    own `updates.jsonl` could be stat'd, so it is in `found`) ties it
    (`grok.helper_links`), with that session as its parent, else `main`. A parent that
    is found but older than `modified_since`, or in `shadow`, still counts, so the time
    filter changes no session's kind. A tie that can't be read is named in `unreadable`,
    and its child is then listed as `main`."""
    found: list[tuple[str, Path, os.stat_result, tuple | None]] = []
    parents: dict[str, str] = {}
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
            summary = updates.with_name("summary.json")
            try:
                side = summary.stat()
                sidecar_stat = (side.st_dev, side.st_ino, side.st_size, side.st_mtime_ns)
            except FileNotFoundError:
                sidecar_stat = None
            except OSError as exc:
                walk.unreadable.append((walk.rel(summary), exc.strerror or str(exc)))
                sidecar_stat = None
            links, parts, unlisted = grok.helper_links(Path(session_dir.path))
            if unlisted is not None:
                walk.unreadable.append((walk.rel(Path(session_dir.path) / grok.HELPERS_DIR),
                                        unlisted))
            walk.unreadable.extend((walk.rel(path), why) for path, why in parts)
            for child, _meta in links:
                if child != session_dir.name:
                    parents.setdefault(child, session_dir.name)
            found.append((session_dir.name, updates, st, sidecar_stat))
    out = []
    for session_id, updates, st, sidecar_stat in found:
        if walk.since_ns is not None and st.st_mtime_ns < walk.since_ns:
            continue
        if session_id in walk.shadow:
            walk.shadowed += 1
            continue
        walk.held.add(session_id)
        parent_id = parents.get(session_id)
        source = Source(GROK, str(updates), session_id,
                        None if parent_id is None else session_id)
        header = walk.header(source, st.st_size, grok_header) if heads else None
        out.append(_listed(source, "main" if parent_id is None else "subagent", walk, st,
                           header=header, sidecar_stat=sidecar_stat, parent_id=parent_id))
    return out


def _muse_sources(root: Path, walk: _Walk, *, heads: bool) -> list[Listed]:
    """Every Muse session file (`YYYY/MM/DD/<id>/session.jsonl`) as `main`, and each
    helper file its session binds (`_muse_helpers`) as `subagent`. Under
    `modified_since` a helper file is kept by its own mtime, never its parent's, so a
    newer helper of an older parent is listed and an older helper of a newer parent is
    not. The parent's file is read for its bindings only when a helper file passes that
    filter. A session in `shadow` keeps its helpers out, whatever their time. A parent
    the filter leaves out is held when a helper of it is listed, so a later root does
    not list that helper again."""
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
                    session_id = session_dir.name
                    parent_fresh = (walk.since_ns is None
                                    or st.st_mtime_ns >= walk.since_ns)
                    if session_id in walk.shadow:
                        if parent_fresh or _muse_helper_passes(walk, Path(session_dir.path)):
                            walk.shadowed += 1
                        continue
                    if parent_fresh:
                        walk.held.add(session_id)
                        source = Source(MUSE, str(path), session_id)
                        header = (walk.header(source, st.st_size, muse_header)
                                  if heads else None)
                        out.append(_listed(source, "main", walk, st, header=header))
                    helpers = _muse_helpers(walk, Path(session_dir.path), path, session_id,
                                            heads=heads)
                    if helpers:
                        walk.held.add(session_id)
                    out.extend(helpers)
    return out


def _muse_helper_passes(walk: _Walk, session_dir: Path) -> bool:
    """Whether a helper file under `session_dir` is new enough for `modified_since`."""
    helpers = session_dir / muse.HELPERS_DIR
    try:
        children = [entry for entry in os.scandir(helpers) if _is_dir(entry)]
    except OSError:
        return False
    for child in children:
        try:
            st = (Path(child.path) / "session.jsonl").stat()
        except OSError:
            continue
        if walk.since_ns is None or st.st_mtime_ns >= walk.since_ns:
            return True
    return False


def _muse_helpers(walk: _Walk, session_dir: Path, path: Path, session_id: str, *,
                  heads: bool) -> list[Listed]:
    """A Muse session's helpers' files, each a `subagent` under its session: one
    `subagent/<child>/session.jsonl` per child the session's file binds
    (`muse.bound_helpers`), its `agent_id` the bound `subagent_id`. Under
    `modified_since` each helper file is kept by its own mtime, the session's file is
    read for those bindings only when a helper file passes the filter, and a folder no
    line binds is named in `unreadable` only then. With no `modified_since`, a folder
    no line binds is named even when it holds no file. The session's file is read only
    when it has a `subagent` folder."""
    helpers = session_dir / muse.HELPERS_DIR
    try:
        children = [entry for entry in os.scandir(helpers) if _is_dir(entry)]
    except FileNotFoundError:
        return []
    except OSError as exc:
        walk.unreadable.append((walk.rel(helpers), exc.strerror or str(exc)))
        return []
    if not children:
        return []
    ordered = sorted(children, key=lambda entry: entry.name)
    if walk.since_ns is None:
        try:
            bound = muse.bound_helpers(path)
        except OSError as exc:
            walk.unreadable.append((walk.rel(helpers), exc.strerror or str(exc)))
            return []
        out = []
        for child in ordered:
            agent_id = bound.get(child.name)
            child_path = Path(child.path) / "session.jsonl"
            if agent_id is None:
                walk.unreadable.append((walk.rel(child.path),
                                        "no line of the session binds it"))
                continue
            try:
                st = child_path.stat()
            except FileNotFoundError:
                continue
            except OSError as exc:
                walk.unreadable.append((walk.rel(child_path), exc.strerror or str(exc)))
                continue
            out.append(_muse_helper_listed(walk, child_path, session_id, agent_id, st,
                                           heads=heads))
        return out
    passing: list[tuple[os.DirEntry, Path, os.stat_result]] = []
    for child in ordered:
        child_path = Path(child.path) / "session.jsonl"
        try:
            st = child_path.stat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            walk.unreadable.append((walk.rel(child_path), exc.strerror or str(exc)))
            continue
        if st.st_mtime_ns < walk.since_ns:
            continue
        passing.append((child, child_path, st))
    if not passing:
        return []
    try:
        bound = muse.bound_helpers(path)
    except OSError as exc:
        walk.unreadable.append((walk.rel(helpers), exc.strerror or str(exc)))
        return []
    out = []
    for child, child_path, st in passing:
        agent_id = bound.get(child.name)
        if agent_id is None:
            walk.unreadable.append((walk.rel(child.path), "no line of the session binds it"))
            continue
        out.append(_muse_helper_listed(walk, child_path, session_id, agent_id, st,
                                       heads=heads))
    return out


def _muse_helper_listed(walk: _Walk, child_path: Path, session_id: str, agent_id: str,
                        st: os.stat_result, *, heads: bool) -> Listed:
    """One helper file as a `subagent` under `session_id`."""
    source = Source(MUSE, str(child_path), session_id, agent_id)
    header = walk.header(source, st.st_size, muse_header) if heads else None
    return _listed(source, "subagent", walk, st, header=header, parent_id=session_id)


def _antigravity_parents(links: Mapping[str, list[str]]) -> dict[str, str]:
    """Each subagent's parent, from the conversations listed and the children each one's
    tracking files name. A child that isn't listed has none. Following the links from the
    conversations no other names reaches each subagent once; a conversation that is
    reached only through a loop of links is taken as a main one, the first by name, so a
    loop leaves no conversation without a place."""
    named = {child for parent, children in links.items()
             for child in children if child != parent}
    parents: dict[str, str] = {}
    placed: set[str] = set()
    for start in sorted(links, key=lambda name: (name in named, name)):
        if start in placed:
            continue
        placed.add(start)
        pending = [start]
        while pending:
            parent = pending.pop(0)
            for child in links[parent]:
                if child in links and child not in placed:
                    placed.add(child)
                    parents[child] = parent
                    pending.append(child)
    return parents


def _antigravity_sources(root: Path, walk: _Walk, *, heads: bool) -> list[Listed]:
    """Each conversation's transcript: a `subagent` when a listed conversation's tracking
    files name it (`antigravity.tracking_links`), else `main`. The links are read for every
    conversation, whatever its time, so `modified_since` changes no conversation's kind."""
    found: list[tuple[str, Path, os.stat_result]] = []
    links: dict[str, list[str]] = {}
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
        tracking = antigravity.tracking_links(Path(session_dir.path))
        if tracking.unreadable is not None:
            walk.unreadable.append((walk.rel(path.parents[1] / "subagents"),
                                    tracking.unreadable))
        links[session_dir.name] = [link.child_id for link in tracking.links
                                   if link.child_id is not None]
        found.append((session_dir.name, path, st))
    parents = _antigravity_parents(links)
    out = []
    for session_id, path, st in found:
        if walk.since_ns is not None and st.st_mtime_ns < walk.since_ns:
            continue
        if session_id in walk.shadow:
            walk.shadowed += 1
            continue
        walk.held.add(session_id)
        parent_id = parents.get(session_id)
        source = Source(ANTIGRAVITY, str(path), session_id,
                        None if parent_id is None else session_id)
        header = walk.header(source, st.st_size, simple_header) if heads else None
        out.append(_listed(source, "main" if parent_id is None else "subagent", walk, st,
                           header=header, parent_id=parent_id))
    return out


def _is_cwd_dir(name: str) -> bool:
    """Whether `name` is a folder Pi keeps one working directory's sessions in
    (`pi.cwd_dir_name`)."""
    return len(name) >= 4 and name.startswith("--") and name.endswith("--")


def _pi_sources(root: Path, walk: _Walk, *, heads: bool) -> list[Listed]:
    """Pi's session files in both of its layouts alike: each file under a `--<cwd>--`
    folder of the root, and each file flat in the root, whose name `pi.session_id_of`
    reads."""
    out = []
    for entry in walk.entries(root):
        if _is_dir(entry):
            if not _is_cwd_dir(entry.name):
                continue
            files = walk.entries(Path(entry.path), listed=True)
        else:
            files = [entry]
        for file in files:
            session_id = pi.session_id_of(file.name)
            if session_id is None or not _is_file(file):
                continue
            st = walk.stat(file, session_id)
            if st is None:
                continue
            source = Source(PI, file.path, session_id)
            header = walk.header(source, st.st_size, pi_header) if heads else None
            out.append(_listed(source, "main", walk, st, header=header))
    return out


def _chat_sources(root: Path, walk: _Walk, *, heads: bool) -> list[Listed]:
    """The chat format files under each app's directory."""
    out = []
    for app_dir in walk.entries(root):
        if not chat.NAME_RE.fullmatch(app_dir.name) or not walk.is_dir(app_dir):
            continue
        for entry in walk.entries(Path(app_dir.path), listed=True):
            key = chat.key_of(app_dir.name, entry.name)
            if key is None:
                continue
            st = walk.file_stat(entry, key)
            if st is None:
                continue
            source = Source(CHAT, entry.path, key)
            header = walk.header(source, st.st_size, chat_header) if heads else None
            out.append(_listed(source, "main", walk, st, header=header))
    return out


def _copilot_sources(root: Path, walk: _Walk, *, heads: bool) -> list[Listed]:
    """Each session's `<session id>/events.jsonl` under the root as `main`, the source of
    its main agent; a session folder with no such file yet gives nothing. Its helpers'
    lines are in the same file, and `subagents` lists them. The stat of `workspace.yaml`,
    which holds the session's title, is the entry's `sidecar_stat`."""
    out = []
    for session_dir in walk.entries(root):
        if not (_is_dir(session_dir) and claude.SAFE_ID_RE.match(session_dir.name)):
            continue
        events = Path(session_dir.path) / copilot.EVENTS_FILE
        try:
            st = events.stat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            walk.unreadable.append((walk.rel(events), exc.strerror or str(exc)))
            continue
        if not stat_mod.S_ISREG(st.st_mode):
            continue
        session_id = session_dir.name
        if session_id in walk.shadow:
            walk.shadowed += 1
            walk.shadowed_ids.add(session_id)
            continue
        walk.held.add(session_id)
        if walk.since_ns is not None and st.st_mtime_ns < walk.since_ns:
            continue
        workspace = events.with_name("workspace.yaml")
        try:
            side = workspace.stat()
            sidecar_stat = (side.st_dev, side.st_ino, side.st_size, side.st_mtime_ns)
        except FileNotFoundError:
            sidecar_stat = None
        except OSError as exc:
            walk.unreadable.append((walk.rel(workspace), exc.strerror or str(exc)))
            sidecar_stat = None
        source = Source(COPILOT, str(events), session_id)
        header = walk.header(source, st.st_size, copilot_header) if heads else None
        out.append(_listed(source, "main", walk, st, header=header,
                           sidecar_stat=sidecar_stat))
    return out


#: The source reader each harness uses; the public function owns their different call
#: signatures.
SOURCE_READERS = {CHAT: _chat_sources, CLAUDE: _claude_sources, CODEX: _codex_sources,
                  OPENCODE: _opencode_sources, MUSE: _muse_sources,
                  GROK: _grok_sources, ANTIGRAVITY: _antigravity_sources,
                  PI: _pi_sources, COPILOT: _copilot_sources}


def _cowork_sources(root: Path, walk: _Walk, *, heads: bool) -> list[Listed]:
    """Every session source under a Cowork root: first each `local_*/.claude/projects`
    transcript (with its subagents), then each `local_*/audit.jsonl` whose session has no
    transcript in this root (with its inline subagents by `parent_tool_use_id`)."""
    out: list[Listed] = []
    local_dirs = list(cowork.iter_local_dirs(root, walk.entries))
    for local_dir in local_dirs:
        projects_dir = local_dir / ".claude" / "projects"
        try:
            with os.scandir(projects_dir):
                pass
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError as exc:
            walk.unreadable.append((walk.rel(projects_dir), exc.strerror or str(exc)))
            continue
        out.extend(_claude_sources(projects_dir, walk, heads=heads))
    transcript_sessions = set(walk.held) | set(walk.shadowed_ids)
    for local_dir in local_dirs:
        audit_path = local_dir / cowork.AUDIT_NAME
        try:
            st = os.stat(audit_path)
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError as exc:
            walk.unreadable.append((walk.rel(audit_path), exc.strerror or str(exc)))
            continue
        if not stat_mod.S_ISREG(st.st_mode):
            continue
        sid, why = cowork.audit_session_id(audit_path)
        if sid is None:
            walk.unreadable.append((walk.rel(audit_path), why or "unreadable audit log"))
            continue
        if sid in transcript_sessions or sid in walk.held:
            continue
        if sid in walk.shadow:
            walk.shadowed += 1
            walk.shadowed_ids.add(sid)
            continue
        walk.held.add(sid)
        if walk.since_ns is not None and st.st_mtime_ns < walk.since_ns:
            continue
        main_src = Source(CLAUDE, str(audit_path), sid)
        main_hdr = walk.header(main_src, st.st_size, cowork.audit_header) if heads else None
        out.append(_listed(main_src, "main", walk, st, header=main_hdr))
        try:
            agent_ids = cowork.audit_subagent_ids(audit_path, end=st.st_size)
        except OSError as exc:
            walk.unreadable.append((walk.rel(audit_path), exc.strerror or str(exc)))
            continue
        for aid in agent_ids:
            sub_src = Source(CLAUDE, str(audit_path), sid, aid)
            sub_hdr = walk.header(sub_src, st.st_size, cowork.audit_header) if heads else None
            out.append(_listed(sub_src, "subagent", walk, st, header=sub_hdr))
    return out


def sources(harness: str, *, root: str | Path | None = None,
            modified_since: float | None = None, heads: bool = True) -> Listing:
    """Every source of `harness` under one root.

    * Claude Code: each main transcript (`<project>/<session>.jsonl`), each subagent file
      (`<project>/<session>/subagents/agent-<id>.jsonl`) and each workflow agent's file
      (`.../subagents/workflows/wf_<id>/agent-<id>.jsonl`), by path. For a Cowork root,
      each `local_*/.claude/projects` transcript and each transcript-less session's
      `local_*/audit.jsonl` with its inline subagents.
    * Codex: each rollout (`<root>/YYYY/MM/DD/rollout-...jsonl`, compressed ones
      included and marked), by path, with the imports file read once for the listing.
    * OpenCode: one source per session row in the database, child sessions included,
      oldest change first.
    * Antigravity: each conversation's transcript
      (`brain/<id>/.system_generated/logs/transcript.jsonl`), by path, one another
      conversation's tracking files name marked `subagent` with its `parent_id`.
    * Pi: each session file (`<time>_<id>.jsonl`), under a `--<cwd>--` folder or flat in
      the root, by path.
    * Copilot: each session's `<session id>/events.jsonl`, as its main agent's source.

    `root` is the projects root, Cowork root, sessions root or database; a path matching
    one of `roots(harness)` is read by that root's kind, and any other path as a plain
    harness root. None takes the harness's configured or default live root (raising
    `moxi.config.ConfigError` when the config file cannot be read). `modified_since`
    (epoch seconds) keeps only sources modified at or after it: a file by its mtime, an
    OpenCode session by its `time_updated`.

    `heads` reads each file's `Header` from its head, up to the size listed: one open per
    file. Without it a file costs one stat and the listing reads no file. An OpenCode
    session's header comes from its row either way.

    While a cut list is configured, the listing is its entries under `root` (its first
    folder for `harness` when None), each with its byte as its size; a root that is none
    of its folders, and a harness it leaves out, is `ok=False`. Raises
    `moxi.config.ConfigError` when the list can't be read.
    """
    _harness(harness)
    cut = configured_cut()
    if cut is not None:
        if root is None:
            first = cut.roots(harness)
            if not first:
                return Listing(harness, str(cut.path), ok=False, held_in=CUT,
                               reason=(_cut_refusal(cut, harness, HarnessRoot(cut.path, CUT))
                                       if harness in cut.left_out else
                                       f"no {harness} session is among those shown here: "
                                       f"{cut.path} lists none"))
            root = first[0].path
        return _cut_listing(cut, harness, _cut_targets(cut, harness, root)[0],
                            modified_since=modified_since, heads=heads)
    if root is not None:
        path = Path(root)
        held_in = root_kind(harness, path)
    else:
        path = default_root(harness)
        held_in = UPLOADED if harness == CHAT else LIVE
    reader = SOURCE_READERS[harness]
    if reader is _opencode_sources:
        listing = _opencode_sources(path, modified_since)
        if held_in == LIVE:
            return listing
        return Listing(listing.harness, listing.root, listing.ok, reason=listing.reason,
                       entries=listing.entries, held_in=held_in)
    what = ("Cowork root" if held_in == COWORK else
            "cloud store" if held_in == CLOUD else
            "projects root" if harness == CLAUDE else "sessions root")
    why = _root_unlistable(path, what)
    if why is not None:
        return Listing(harness, str(path), ok=False, reason=why, held_in=held_in)
    walk = _Walk(path, modified_since)
    imports = None
    if reader is _claude_sources:
        entries = (_cowork_sources(path, walk, heads=heads) if held_in == COWORK
                   else _claude_sources(path, walk, heads=heads))
    elif reader is _codex_sources:
        imports = codex.read_imports(codex.imports_path(path))
        entries = _codex_sources(path, walk, heads=heads, imports=imports)
    elif reader in (_muse_sources, _grok_sources, _antigravity_sources, _pi_sources,
                    _copilot_sources, _chat_sources):
        entries = reader(path, walk, heads=heads)
    else:  # held by the table walk test
        raise ValueError(f"{harness!r} is not a harness sessions reads")
    entries.sort(key=lambda e: (e.rel_path, e.source.agent_id or ""))
    return Listing(harness, str(path), ok=True, entries=tuple(entries),
                   unreadable=tuple(walk.unreadable), imports=imports, held_in=held_in)


def _cut_kind(harness: str, entry: Any) -> str:
    if harness == CODEX:
        return "rollout"
    return "subagent" if entry.role == "subagent" else "main"


def _cut_header(harness: str, source: Source, size: int, imports: Any) -> Header | None:
    """The header of a cut entry's file, read from its head up to `size`, or None when it
    can't be opened."""
    try:
        with open(source.path, "rb") as fh:
            if harness == CODEX:
                return codex_header(source, codex_head(fh, size), imports)
            reader = {CLAUDE: claude_header, PI: pi_header}[harness]
            return reader(source, fh, size)
    except OSError:
        return None


def _cut_listing(cut: ConfiguredCut, harness: str, target: HarnessRoot, *,
                 modified_since: float | None = None, heads: bool = True,
                 checks: dict | None = None) -> Listing:
    """One folder of the cut list as a listing: its transcript entries that check out,
    each with its byte as its size, and why each other one is refused in `unreadable`.
    `checks` holds entries already checked (`check_cut`)."""
    if target.held_in != CUT:
        return Listing(harness, str(target.path), ok=False, held_in=target.held_in,
                       reason=_cut_refusal(cut, harness, target))
    members = cut.listed(harness, target.path)
    if checks is None:
        checks = check_cut(members)
    at_ns = int(cut.at * 1_000_000_000)
    since_ns = None if modified_since is None else int(modified_since * 1_000_000_000)
    imports = (codex.read_imports(codex.imports_path(target.path))
               if harness == CODEX else None)
    entries: list[Listed] = []
    unreadable: list[tuple[str, str]] = []
    for entry in members:
        check = checks[entry]
        if check.reason is not None:
            unreadable.append((entry.rel_path, check.reason))
            continue
        st = check.stat
        mtime_ns = min(st.st_mtime_ns, at_ns)
        if since_ns is not None and mtime_ns < since_ns:
            continue
        source = Source(harness, check.path, entry.session, entry.agent)
        header = _cut_header(harness, source, entry.byte, imports) if heads else None
        entries.append(Listed(source=source, kind=_cut_kind(harness, entry),
                              rel_path=entry.rel_path, size=entry.byte, mtime_ns=mtime_ns,
                              dev=st.st_dev, ino=st.st_ino, workflow_id=entry.workflow,
                              header=header))
    entries.sort(key=lambda e: (e.rel_path, e.source.agent_id or ""))
    return Listing(harness, str(target.path), ok=True, entries=tuple(entries),
                   unreadable=tuple(unreadable), imports=imports, held_in=CUT,
                   empty=not members)


def _cut_corpus(cut: ConfiguredCut, harness: str, since: Any, *,
                heads: bool) -> tuple[Listing, ...]:
    """`corpus` through the cut list: each of its folders for `harness`, every entry
    checked at once, so archive folders are tested together, one wait."""
    targets = cut.roots(harness)
    if not targets and harness in cut.left_out:
        return (Listing(harness, str(cut.path), ok=False, held_in=CUT,
                        reason=_cut_refusal(cut, harness, HarnessRoot(cut.path, CUT))),)
    checks = check_cut(entry for target in targets
                       for entry in cut.listed(harness, target.path))
    return tuple(_cut_listing(cut, harness, target,
                              modified_since=_since_of(since, str(target.path)),
                              heads=heads, checks=checks)
                 for target in targets)


# --- corpus -------------------------------------------------------------------------------

def _since_of(since: Any, root_dir: str) -> float | None:
    if not since:
        return None
    for key, value in since.items():
        if str(key) == root_dir and value is not None:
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
              imports: Any, shadow: frozenset[str],
              held_in: str, file_is_offline: Callable[[os.stat_result], bool] | None = None,
              on_progress: Callable[[], None] | None = None) -> tuple[Listing, set[str]]:
    """One folder of a corpus, listed in this process, and the sessions it holds."""
    what = ("archive folder" if held_in == ARCHIVE else
            "Cowork root" if held_in == COWORK else
            "cloud store" if held_in == CLOUD else
            "projects root" if harness == CLAUDE else "sessions root")
    empty, why = _top(path)
    if why is not None:
        return Listing(harness, str(path), ok=False, reason=f"{what} {why}",
                       held_in=held_in), set()
    if empty is None:
        return Listing(harness, str(path), ok=False, reason=f"{what} does not exist",
                       held_in=held_in, absent=True), set()
    walk = _Walk(path, since, gone_is_error=True, shadow=shadow,
                 file_is_offline=file_is_offline, on_progress=on_progress)
    if harness == CLAUDE:
        entries = (_cowork_sources(path, walk, heads=heads) if held_in == COWORK
                   else _claude_sources(path, walk, heads=heads))
    elif harness == CODEX:
        entries = _codex_sources(path, walk, heads=heads, imports=imports)
    elif harness in (MUSE, GROK, ANTIGRAVITY, PI, COPILOT, CHAT):
        entries = SOURCE_READERS[harness](path, walk, heads=heads)
    else:
        raise ValueError(f"{harness!r} is not a harness sessions reads")
    entries.sort(key=lambda e: (e.rel_path, e.source.agent_id or ""))
    return Listing(harness, str(path), ok=True, entries=tuple(entries),
                   unreadable=tuple(walk.unreadable), imports=imports,
                   held_in=held_in, empty=empty, shadowed=walk.shadowed), walk.held


def corpus(harness: str, *, since: Any = None, heads: bool = True) -> tuple[Listing, ...]:
    """Every root of `harness` in `roots(harness)` order, one `Listing` each (each with
    its `held_in`).

    * A later root's listing leaves out every source whose session id an earlier root
      holds, whatever that source's time, and counts them in its `shadowed`; such a
      session is read from the earlier root only.
    * `since` maps a root (its path as the listing names it, `Listing.root`) to the epoch
      seconds of its last walk: that root lists only sources modified at or after it. A
      root it doesn't name is listed whole. `heads` is as `sources` takes it.
    * The archive folders are tested together first (`archives.archive_answers`), at most
      one `archives.answer_wait_s` however many don't answer. One that doesn't answer is
      `ok=False` with the reason, never an empty listing. Non-archive roots are local and
      never tested.
    * A live root that does not exist is `absent` (`ok=False`), holds nothing, and the
      later roots are listed. A live root that exists and can't be listed lists none of
      the later roots (each `ok=False`), since which of their sessions it holds is not
      known.
    * A listing records in `unreadable`, at any depth, a directory it can't list, a file
      it can't stat or open, an audit log with no `system/init` in its first 1 MiB, and an
      entry it listed and then found gone. `empty` marks a folder whose top level holds no
      entry at all.
    * Every Codex folder is read with the live root's imports file, Codex's own record of
      the threads it imported.
    * OpenCode has its live database (`sources("opencode")`'s), then the upload store's
      database once an upload made it; a session the live database holds is left out of
      the store's listing and counted in its `shadowed`.
    * Chat lists its upload root alone, with `absent` set while the folder is missing.

    While a cut list is configured, one listing per folder of the list for `harness`, as
    `sources` lists it, with every entry checked at once; a harness the list leaves out
    is one `ok=False` listing named for the list.

    Raises `moxi.config.ConfigError` when sessions' config, or the cut list it names,
    cannot be read. Writes nothing in any folder.
    """
    _harness(harness)
    cut = configured_cut()
    if cut is not None:
        return _cut_corpus(cut, harness, since, heads=heads)
    if harness == CHAT:
        path = default_root(CHAT)
        listing, _ = _list_dir(CHAT, path, since=_since_of(since, str(path)),
                               heads=heads, imports=None, shadow=frozenset(), held_in=UPLOADED)
        return (listing,)
    all_roots = harness_roots(harness)
    live = all_roots[0].path
    later = all_roots[1:]
    if harness == OPENCODE:
        return _opencode_corpus(live, later, since)
    imports = codex.read_imports(codex.imports_path(live)) if harness == CODEX else None
    first, held = _list_dir(harness, live, since=_since_of(since, str(live)),
                            heads=heads, imports=imports, shadow=frozenset(),
                            held_in=LIVE)
    out = [first]
    if not first.ok and not first.absent:
        why = (f"not asked: the live root {live} could not be listed, so which of this "
               "folder's sessions it holds is not known")
        out.extend(Listing(harness, str(hr.path), ok=False, reason=why,
                           held_in=hr.held_in)
                   for hr in later)
        return tuple(out)
    archive_paths = [str(hr.path) for hr in later if hr.held_in == ARCHIVE]
    said = archives.archive_answers(archive_paths) if archive_paths else {}
    shadow = set(held)
    for hr in later:
        root_str = str(hr.path)
        if hr.held_in == ARCHIVE:
            answer = said[root_str]
            if not answer.ok:
                out.append(Listing(harness, root_str, ok=False,
                                   reason=f"archive folder offline: {answer.reason}",
                                   held_in=ARCHIVE))
                continue
        listing, held = _list_dir(harness, hr.path,
                                  since=_since_of(since, root_str), heads=heads,
                                  imports=imports, shadow=frozenset(shadow),
                                  held_in=hr.held_in)
        out.append(listing)
        shadow |= held
    return tuple(out)


def _opencode_corpus(live: Path, later: Sequence[HarnessRoot],
                     since: Any) -> tuple[Listing, ...]:
    """OpenCode's corpus: its live database, then each later database (the upload
    store's), each leaving out the sessions an earlier one holds."""
    first_since = _since_of(since, str(live))
    first = _opencode_sources(live, first_since)
    out = [first]
    if not later:
        return tuple(out)
    held = _opencode_ids(first, live, whole=first_since is None)
    for hr in later:
        root_since = _since_of(since, str(hr.path))
        listing = _opencode_sources(hr.path, root_since)
        if listing.ok:
            kept = tuple(e for e in listing if e.source.session_id not in held)
            held |= _opencode_ids(listing, hr.path, whole=root_since is None)
            listing = Listing(OPENCODE, listing.root, ok=True, entries=kept,
                              shadowed=len(listing) - len(kept), held_in=hr.held_in)
        else:
            listing = Listing(OPENCODE, listing.root, ok=False, reason=listing.reason,
                              held_in=hr.held_in)
        out.append(listing)
    return tuple(out)


def _opencode_ids(listing: Listing, database: Path, *, whole: bool) -> set[str]:
    """Every session id a database holds: from its listing when that was whole, else
    read again (a listing since a time leaves the older sessions out)."""
    if not listing.ok:
        return set()
    if whole:
        return {e.source.session_id for e in listing}
    from .opencode import Snapshot

    try:
        with Snapshot(database) as snap:
            return {row.id for row in snap.sessions()}
    except Unreadable:
        return {e.source.session_id for e in listing}


# --- subagents ------------------------------------------------------------------------------

@dataclass(frozen=True)
class Subagent:
    """One subagent a listing found.

    `source` is what to read, and a read of this entry stops at `size` (None for an
    OpenCode child session). The labels: `agent_type`, `description`, `tool_use_id` (the
    parent's call that spawned it), `spawn_depth`, `parent_agent_id` (the subagent that
    spawned it, None under the main session), `workflow_id` (a Claude workflow's
    `wf_<id>`) and `plugin_steered`. A Claude or OpenCode label is None where the
    harness did not say; a Codex label is `UNKNOWN` where Codex wrote nothing for it, and
    None where it wrote a null. An Antigravity label is `UNKNOWN`, since its tracking
    files are not read, but for `parent_agent_id` when the parent is itself a subagent's
    entry. A Copilot label is `UNKNOWN` where its `subagent.started` line says nothing,
    and its `spawn_depth` is `UNKNOWN`: Copilot writes none.

    `plugin_steered` is Claude Code's alone: True for a subagent a plugin started, as its
    sidecar's `pluginSteered` says, False where the sidecar says `false`. An entry where
    it is None or False is one the session's own agent started, as far as anybody knows.
    Every other harness's entry, and a Cowork audit log's, has None.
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
    plugin_steered: Any = None

    def as_dict(self) -> dict[str, Any]:
        """The entry as JSON-ready data: an unknown label left out and named in
        `"unknown"`."""
        out: dict[str, Any] = {"agent_id": self.agent_id, "path": self.source.path,
                               "session_id": self.source.session_id, "size": self.size}
        unknown = []
        for name in ("agent_type", "description", "tool_use_id", "spawn_depth",
                     "parent_agent_id", "workflow_id", "plugin_steered"):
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
    be read while the rest was: a Claude directory that could not be listed, a Codex
    child thread the parent names whose rollout could not be found or read (its thread id
    in place of a path), an Antigravity child whose transcript could not be (its
    conversation id) or a tracking entry that names none, or a Copilot helper whose parent
    can't be told (its agent id) or a start line that can't be read (`line <n>`). `header` is the parent's
    OpenCode header, read in the same snapshot as the listing, else None. Iterating gives
    the entries.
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


def _audit_subagents(source: Source, bound: int | None) -> SubagentListing:
    if source.agent_id is not None:
        return SubagentListing(source, NONE)
    try:
        st = os.stat(source.path)
        agent_ids = cowork.audit_subagent_ids(source.path,
                                              end=st.st_size if bound is None else min(st.st_size, bound))
    except OSError as exc:
        return SubagentListing(source, UNREADABLE,
                               f"the audit log cannot be read: {exc.strerror or exc}")
    if not agent_ids:
        return SubagentListing(source, NONE)
    size = st.st_size if bound is None else min(st.st_size, bound)
    entries = tuple(
        Subagent(agent_id=aid,
                 source=Source(CLAUDE, source.path, source.session_id, aid),
                 size=size, tool_use_id=aid)
        for aid in agent_ids)
    return SubagentListing(source, LISTED, entries=entries)


def _claude_subagents(source: Source, bound: int | None = None) -> SubagentListing:
    if cowork.is_audit_source(source):
        return _audit_subagents(source, bound)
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
        size = hit.size if hit.size is not None else os.stat(hit.source.path).st_size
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


def _codex_subagents(source: Source, bound: int | None,
                     root: Path | None = None) -> SubagentListing:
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
    if root is None:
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


def _antigravity_subagents(source: Source) -> SubagentListing:
    path = Path(source.path)
    session_dir = antigravity.conversation_dir(path)
    if session_dir is None:
        return SubagentListing(source, UNREADABLE,
                               "the transcript sits in no conversation folder")
    try:
        os.stat(path)
    except OSError as exc:
        return SubagentListing(source, UNREADABLE,
                               f"the transcript cannot be read: {exc.strerror or exc}")
    tracking = antigravity.tracking_links(session_dir)
    if tracking.unreadable is not None:
        return SubagentListing(source, UNREADABLE,
                               f"the subagents folder cannot be listed: {tracking.unreadable}")
    own_id = source.session_id or session_dir.name
    entries = []
    parts = [(entry.linked, "is not a tracking file that names a conversation")
             for entry in tracking.holds]
    children = dict.fromkeys(link.child_id for link in tracking.links
                             if link.child_id is not None)
    for child_id in children:
        if child_id == own_id:
            parts.append((child_id, "its tracking file names its own conversation"))
            continue
        child_path = (session_dir.parent / child_id / ".system_generated" / "logs"
                      / "transcript.jsonl")
        try:
            size = os.stat(child_path).st_size
        except OSError as exc:
            parts.append((child_id, f"its transcript cannot be read: {exc.strerror or exc}"))
            continue
        entries.append(Subagent(
            agent_id=child_id, source=Source(ANTIGRAVITY, str(child_path), child_id, child_id),
            size=size, agent_type=UNKNOWN, description=UNKNOWN, tool_use_id=UNKNOWN,
            spawn_depth=UNKNOWN,
            parent_agent_id=UNKNOWN if source.agent_id is None else source.agent_id))
    if entries:
        return SubagentListing(source, LISTED, entries=tuple(entries),
                               unreadable_parts=tuple(parts))
    if parts:
        return SubagentListing(source, UNREADABLE,
                               "; ".join(f"{where}: {why}" for where, why in parts),
                               unreadable_parts=tuple(parts))
    return SubagentListing(source, NONE)


def _grok_subagents(source: Source) -> SubagentListing:
    path = Path(source.path)
    session_dir = path.parent
    try:
        os.stat(path)
    except OSError as exc:
        return SubagentListing(source, UNREADABLE,
                               f"the updates file cannot be read: {exc.strerror or exc}")
    links, parts, unlisted = grok.helper_links(session_dir)
    if unlisted is not None:
        return SubagentListing(source, UNREADABLE,
                               f"the subagents folder cannot be listed: {unlisted}")
    root = session_dir.parent.parent
    entries = []
    for child, meta in links:
        if child == session_dir.name:
            parts.append((child, "its meta.json names its own session"))
            continue
        near = session_dir.parent / child / "updates.jsonl"
        paths = [near] if near.is_file() else sorted(
            found for group in _groups(root)
            if (found := group / child / "updates.jsonl").is_file())
        if not paths:
            parts.append((child, "its updates file is not there"))
            continue
        try:
            size = os.stat(paths[0]).st_size
        except OSError as exc:
            parts.append((child, f"its updates file cannot be read: {exc.strerror or exc}"))
            continue
        entries.append(Subagent(
            agent_id=child, source=Source(GROK, str(paths[0]), child, child), size=size,
            agent_type=meta.get("subagent_type", UNKNOWN),
            description=meta.get("description", UNKNOWN), tool_use_id=UNKNOWN,
            spawn_depth=UNKNOWN, parent_agent_id=UNKNOWN))
    return _listing_of(source, entries, parts)


def _groups(root: Path) -> list[Path]:
    """The working-directory folders of a Grok sessions root; none when it can't be
    listed."""
    try:
        return [Path(entry.path) for entry in os.scandir(root) if _is_dir(entry)]
    except OSError:
        return []


def _muse_subagents(source: Source, bound: int | None) -> SubagentListing:
    path = Path(source.path)
    if source.agent_id is not None:
        # Muse 1.5.5 gives a helper no tool that starts one.
        return SubagentListing(source, NONE)
    helpers = path.parent / muse.HELPERS_DIR
    try:
        size = os.stat(path).st_size
        named = muse.bound_helpers(path, None if bound is None else min(size, bound))
    except OSError as exc:
        return SubagentListing(source, UNREADABLE,
                               f"the session file cannot be read: {exc.strerror or exc}")
    try:
        helper_names = sorted(entry.name for entry in os.scandir(helpers) if _is_dir(entry))
    except FileNotFoundError:
        helper_names = []
    except OSError as exc:
        return SubagentListing(source, UNREADABLE,
                               f"the subagent folder cannot be listed: {exc.strerror or exc}")
    entries = []
    parts = [(str(helpers / name), "no line of the session binds it")
             for name in helper_names if name not in named]
    for child, agent_id in named.items():
        child_path = helpers / child / "session.jsonl"
        try:
            child_size = os.stat(child_path).st_size
        except OSError as exc:
            parts.append((agent_id, f"its session file cannot be read: {exc.strerror or exc}"))
            continue
        entries.append(Subagent(
            agent_id=agent_id, source=Source(MUSE, str(child_path), source.session_id,
                                             agent_id),
            size=child_size, agent_type=UNKNOWN, description=UNKNOWN, tool_use_id=UNKNOWN,
            spawn_depth=UNKNOWN, parent_agent_id=None))
    return _listing_of(source, entries, parts)


def _copilot_subagents(source: Source, bound: int | None) -> SubagentListing:
    """The helpers the agent `source` names started, from the `subagent.started` lines of
    its session's file up to `bound`: each one whose start's `toolCallId` is a call of
    that agent. A helper whose parent can't be told, and a start line that can't be read
    or names no helper, is named in `unreadable_parts` of every listing of the file."""
    path = Path(source.path)
    try:
        size = os.stat(path).st_size
        end = size if bound is None else min(size, bound)
        helpers = copilot.helper_starts(path, end)
    except OSError as exc:
        return SubagentListing(source, UNREADABLE,
                               f"the session file cannot be read: {exc.strerror or exc}")
    session_id = source.session_id or path.parent.name
    entries = []
    parts: list[tuple[str, str]] = [(f"line {line}", why) for line, why in helpers.unread]
    for start in helpers.started:
        known_parent, parent = helpers.parent(start)
        if not known_parent:
            why = ("its subagent.started line names no toolCallId" if start.call_id is None
                   else f"no agent's tool.execution_start has its toolCallId "
                        f"{start.call_id}")
            parts.append((start.agent_id, f"its parent can't be told: {why}"))
            continue
        if parent != source.agent_id or start.agent_id == source.agent_id:
            continue
        entries.append(Subagent(
            agent_id=start.agent_id,
            source=Source(COPILOT, str(path), session_id, start.agent_id), size=end,
            agent_type=start.agent_type if start.agent_type is not None else UNKNOWN,
            description=start.description if start.description is not None else UNKNOWN,
            tool_use_id=start.call_id, spawn_depth=UNKNOWN, parent_agent_id=parent))
    return _listing_of(source, entries, parts)


def _listing_of(source: Source, entries: list[Subagent],
                parts: list[tuple[str, str]]) -> SubagentListing:
    if entries:
        return SubagentListing(source, LISTED, entries=tuple(entries),
                               unreadable_parts=tuple(parts))
    if parts:
        return SubagentListing(source, UNREADABLE,
                               "; ".join(f"{where}: {why}" for where, why in parts),
                               unreadable_parts=tuple(parts))
    return SubagentListing(source, NONE)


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
    * Antigravity: the conversations its tracking files name
      (`antigravity.tracking_links`), each looked for beside it under the same `brain`
      folder; no tracking file's content is read. A child whose transcript is not there,
      and an entry that names no child, is named in `unreadable_parts`.
    * Grok Build: the child sessions its `subagents/<id>/meta.json` files name
      (`grok.helper_links`), each found beside it, else in another working-directory
      folder of the same root, and labelled from its meta.json. A meta.json that can't
      be read, or whose child's updates file isn't found, is named in
      `unreadable_parts`; no `subagents` folder is `none`. Grok ties a helper's own
      helper in the top session's folder, so a top session's listing holds its whole
      tree, as Claude Code's does, and a helper's own listing is `none`.
    * Muse Code: the helpers the session's file binds
      (`subagent.control.child_session_bound` with layout `nested_session_v1`), each
      read from `subagent/<child session id>/session.jsonl`, its `agent_id` the bound
      `subagent_id`. A bound child whose file is missing, and a folder there that no
      line binds, is named in `unreadable_parts`. Muse's own reminder observers are not
      helpers and are not listed. A helper's own listing is `none`: Muse gives a
      helper no tool that starts one.
    * Copilot: the helpers the session's file starts (`copilot.helper_starts`), each one
      whose `subagent.started` names a call of the agent the source names: its source is
      the same file with the helper's `agentId`, labelled from that line (`agentType`,
      `agentDescription`, its `toolCallId` as `tool_use_id`, its parent as
      `parent_agent_id`, None under the main agent). A helper whose parent can't be told
      (no agent's `tool.execution_start` has its `toolCallId`), and a start line that
      can't be read or names no helper, is named in `unreadable_parts` of every listing
      of the file. A file with no helper is `none`.

    How deep a listing goes differs by harness. Claude Code's listing of a session holds
    every agent of the session, one a subagent spawned included. A Codex listing, like
    OpenCode's, Antigravity's and Copilot's, holds the direct children only; a nested spawn is listed by calling
    `subagents()` on the child's entry, so a caller that wants the whole tree recurses.

    While a cut list is configured, the session's file is read only as its entry holds
    it, up to its byte: a Claude Code session's subagents are its subagent entries, each
    with its byte as its size and the ones that no longer check out in
    `unreadable_parts`; a Codex rollout's children are looked up among the list's
    entries under the rollout's folder. A source the list doesn't hold, or whose entry
    no longer checks out, and a harness it leaves out, is `unreadable` with why.

    Never raises for what the place holds or whether it can be read. Raises ValueError for
    something that is not a source, or an OpenCode source that names no session.
    """
    try:
        cut = configured_cut()
    except ConfigError as exc:
        return SubagentListing(plain_unpack(source)[0], UNREADABLE, str(exc))
    if cut is not None:
        return _cut_subagents(cut, source)
    source, bound = plain_unpack(source)
    reader = SUBAGENT_READERS[source.harness]
    if reader in (_codex_subagents, _claude_subagents, _muse_subagents,
                  _copilot_subagents):
        return reader(source, bound)
    return reader(source)


def _cut_subagents(cut: ConfiguredCut, item: Any) -> SubagentListing:
    """`subagents` through the cut list: the parent read from its entry, up to its byte;
    a Claude Code session's subagents are its subagent entries, a Codex rollout's
    children are found among the list's entries."""
    source, bound = plain_unpack(item)
    reader = SUBAGENT_READERS[source.harness]
    if reader is _no_subagents:
        return reader(source)
    if source.harness in cut.left_out:
        return SubagentListing(source, UNREADABLE, _cut_refusal(
            cut, source.harness, HarnessRoot(Path(source.path), LIVE)))
    entry = cut.entry_for(source)
    if entry is None:
        return SubagentListing(source, UNREADABLE, cut.not_held(source.path))
    check = check_cut([entry])[entry]
    if check.reason is not None:
        return SubagentListing(source, UNREADABLE, check.reason)
    bound = entry.byte if bound is None else min(bound, entry.byte)
    read = source._replace(path=check.path)
    if source.harness == CODEX:
        return _codex_subagents(read, bound, Path(entry.root))
    if cowork.is_audit_source(read):
        return _audit_subagents(read, bound)
    wanted = entry.session.lower()
    members = [e for e in cut.listed(CLAUDE, entry.root)
               if e.role == "subagent" and e.session.lower() == wanted]
    checks = check_cut(members)
    entries = []
    parts = []
    for member in members:
        found = checks[member]
        labels = sidecar_labels(found.path or member.path)
        if source.agent_id is not None and labels["parent_agent_id"] != source.agent_id:
            continue
        if found.reason is not None:
            parts.append((member.rel_path, found.reason))
            continue
        entries.append(Subagent(agent_id=member.agent,
                                source=Source(CLAUDE, found.path, member.session,
                                              member.agent),
                                size=member.byte, **labels))
    entries.sort(key=lambda e: e.source.path)
    if entries:
        return SubagentListing(read, LISTED, entries=tuple(entries),
                               unreadable_parts=tuple(parts))
    if parts:
        return SubagentListing(read, UNREADABLE,
                               "; ".join(f"{path}: {why}" for path, why in parts),
                               unreadable_parts=tuple(parts))
    return SubagentListing(read, NONE)


#: The subagent reader each harness uses.
SUBAGENT_READERS = {CHAT: _no_subagents, CLAUDE: _claude_subagents, CODEX: _codex_subagents,
                    OPENCODE: _opencode_subagents, MUSE: _muse_subagents,
                    GROK: _grok_subagents, ANTIGRAVITY: _antigravity_subagents,
                    PI: _no_subagents, COPILOT: _copilot_subagents}


# --- session_of ----------------------------------------------------------------------------

_CODEX_THREAD_RE = re.compile(
    r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})"
    r"\.jsonl(?:\.zst)?$"
)


#: The folders Muse keeps its sessions under, below the root: a year, a month and a day.
_MUSE_DATE_RES = (re.compile(r"[0-9]{4}"), re.compile(r"[0-9]{2}"), re.compile(r"[0-9]{2}"))


def _muse_session(parts: tuple[str, ...]) -> str | None:
    """The session folder's name in `YYYY/MM/DD/<session>/...`, None above it."""
    depth = len(_MUSE_DATE_RES)
    if len(parts) <= depth or not all(
            date_re.fullmatch(part) for date_re, part in zip(_MUSE_DATE_RES, parts)):
        return None
    return parts[depth] if claude.SAFE_ID_RE.match(parts[depth]) else None


def _plain_claude_session(parts: tuple[str, ...]) -> str | None:
    if len(parts) < 2:
        return None
    name = parts[1]
    if name.endswith(".jsonl"):
        name = name[:-len(".jsonl")]
    if name and "." not in name and claude.SAFE_ID_RE.match(name):
        return name
    return None


def session_of(harness: str, root: str | os.PathLike,
               path: str | os.PathLike) -> str | None:
    """The session id that `path` under `root` belongs to, read by `root`'s kind in
    `roots(harness)` (or as a plain harness root when `root` isn't one), or None when
    `path` names no single session (a folder above the sessions, an OpenCode database, or
    an unreadable audit log).

    Reads only the path's text for every path except a Cowork `audit.jsonl`, whose head it
    reads up to its first `system/init` line (at most 1 MiB) to learn the session id.
    """
    _harness(harness)
    if harness == OPENCODE:
        return None
    root_path = Path(os.path.normpath(os.fspath(root)))
    target_path = Path(os.path.normpath(os.fspath(path)))
    try:
        rel = target_path.relative_to(root_path)
    except ValueError:
        return None
    parts = rel.parts
    if not parts:
        return None
    if harness == CHAT:
        return chat.key_of(*parts) if len(parts) == 2 else None
    if harness == CODEX:
        match = _CODEX_THREAD_RE.search(parts[-1])
        return match.group(1).lower() if match else None
    if harness == PI:
        return pi.session_id_of(parts[-1]) if len(parts) <= 2 else None
    if harness == COPILOT:
        return parts[0] if claude.SAFE_ID_RE.match(parts[0]) else None
    if harness == MUSE:
        return _muse_session(parts)
    held_in = root_kind(harness, root_path)
    if held_in == CUT:
        cut_root = next((hr for hr in harness_roots(harness)
                         if os.path.normpath(hr.path) == os.path.normpath(root_path)), None)
        held_in = cut_root.cut_from if cut_root is not None else LIVE
    if held_in == COWORK:
        for idx, segment in enumerate(parts[:cowork.MAX_DEPTH]):
            if cowork.LOCAL_SESSION_DIR.match(segment):
                rest = parts[idx + 1:]
                if len(rest) >= 4 and rest[0] == ".claude" and rest[1] == "projects":
                    return _plain_claude_session(rest[2:])
                if rest == (cowork.AUDIT_NAME,):
                    sid, _why = cowork.audit_session_id(target_path)
                    return sid
                return None
        return None
    return _plain_claude_session(parts)


__all__ = ["find", "sources", "corpus", "subagents", "session_of", "Found", "Probe", "Hit",
           "Listing", "Listed", "SubagentListing", "Subagent", "HIT", "MISS", "UNREADABLE",
           "REFUSED", "LISTED", "NONE", "UNSUPPORTED", "GONE"]
