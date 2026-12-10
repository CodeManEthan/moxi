"""What a read names and what it returns beside its records: `Source`, `Header`, the roots.

A `Source` names one record store unit: a Claude Code transcript or subagent file, a Codex
rollout, or OpenCode's database (with the session read in it). A `Header` holds the
session facts a read found beside its records, taken from the same snapshot as them.

**The roots.** Each harness has one root a read starts from when its caller hands none in:
Claude Code's projects root, Codex's sessions root and OpenCode's database. Each is the
config key that names it when one does, else the harness's own default over the
environment the caller hands in (this process's when it hands in none). Claude can then
have more live projects roots, one for each account folder in `claude.account_dirs`.
No reader reaches a root its caller did not give or configure. Pi's root is read by
`pi_root`, from config `pi.root` or Pi's own rule.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO, NamedTuple

from moxi import harnesses as harness_table

from . import claude, codex, grok, pi
from .shape import (ANTIGRAVITY, CLAUDE, CODEX, GROK, HARNESSES, MUSE, OPENCODE, PI,
                    UNKNOWN)

#: How far a header looks into a file's head for its facts: the first lines, up to this
#: many lines and this many bytes. A fact not written there is unknown.
HEAD_LINES = 64
HEAD_BYTES = 262144

#: A workflow agent's directory under a session's `subagents/workflows/`.
WORKFLOW_DIR = re.compile(r"^wf_[A-Za-z0-9_-]+$")


class Source(NamedTuple):
    """One record store unit: `(harness, path, session_id, agent_id)`.

    `path` is the file, or OpenCode's database. `session_id` is the session the records
    belong to (a Claude subagent's file carries its parent session's id; None reads an
    OpenCode database whole in `records_since`). `agent_id` is the subagent's id for a
    subagent's file or an OpenCode child session, else None.

    A read of a `Source` on its own has no listed-size bound: it reads up to the size the
    file has when the read opens it. Only a read of a listing entry (from `sources()` or
    `subagents()`) stops at the size the listing saw, so the listing and the records read
    under it agree.
    """

    harness: str
    path: str
    session_id: str | None
    agent_id: str | None = None


def unpack(item: Any) -> tuple[Source, int | None]:
    """A read's source and its size bound: a listing entry carries both, a `Source` has
    no bound. Raises ValueError for anything else, or a harness sessions does not read."""
    bound = None
    if not isinstance(item, Source) and isinstance(getattr(item, "source", None), Source):
        bound = item.size
        item = item.source
    if not isinstance(item, Source):
        raise ValueError(f"{item!r} is not a Source or a listing entry")
    if item.harness not in HARNESSES:
        raise ValueError(f"{item.harness!r} is not a harness sessions reads")
    return item, bound


# --- the header ---------------------------------------------------------------------------

@dataclass(frozen=True, kw_only=True)
class Header:
    """The session facts a read found beside its records.

    * `harness`, `session_id`, `agent_id`: whose records these are.
    * `cwd`, `title`, `version`: the session's directory, its title and the harness's
      version as written (Claude's `version`, Codex line 1's `cli_version`, OpenCode's
      session `version`). `title` is OpenCode's alone. Codex writes no title. Claude Code
      writes a name the session was given as `custom-title` lines, which can stand among a
      file's first lines and anywhere after them: they come as `title` markers among the
      records, the header does not read them, and `claude_head_name` reads the newest one
      in a file's head.
    * `started`: when the session started, in epoch seconds: the time of the first of a
      Claude file's first lines that has one, Codex line 1's `timestamp`, OpenCode's
      `time_created`.
    * `parent`: the session this one came from: a Claude subagent's parent session, an
      OpenCode child's parent, a forked Codex thread's `forked_from_id` (a spawned
      thread's parent when line 1 has no `forked_from_id`); else None.
    * Claude: `entrypoint` (`cli`, `sdk-cli`, ...), as the first line that has one writes
      it; `labels`, a subagent's sidecar labels (`agent_type`, `description`,
      `tool_use_id`, `spawn_depth`, `parent_agent_id`, `workflow_id`), None for a main
      transcript. A sidecar that cannot be read costs its labels (each None), not the read.
    * Codex: `codex_source` (line 1's `source`), `meta` (line 1's `session_meta` facts),
      `import_marks` (`codex.ImportMarks`) and `spawn`, the spawn link line 1 names for a
      thread another thread spawned (`codex.SpawnLink`: parent thread, depth, agent path,
      nickname and role), None for a thread no thread spawned, `UNKNOWN` with no line 1.
    * OpenCode: `session_row` (`opencode.SessionRow`).
    * Pi: from the file's line 1, `cwd`, `started` and, for a fork, `parent` (the parent
      session's id); `version` stays `UNKNOWN`, since line 1 writes the session format's
      version, not Pi's; `extra` holds that format version as "format_version" and,
      for a fork, the parent's file as line 1 names it as "parent_session".

    A fact the source did not write is `UNKNOWN`; an object a harness never has is None.
    """

    harness: str
    session_id: Any = UNKNOWN
    agent_id: str | None = None
    cwd: Any = UNKNOWN
    title: Any = UNKNOWN
    version: Any = UNKNOWN
    started: Any = UNKNOWN
    parent: Any = None
    entrypoint: Any = UNKNOWN
    labels: Mapping[str, Any] | None = None
    codex_source: Any = UNKNOWN
    meta: Mapping[str, Any] | None = None
    import_marks: Any = None
    spawn: Any = None
    session_row: Any = None
    by_program: Any = UNKNOWN
    extra: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        """The header as JSON-ready data: an unknown fact left out and named in
        `"unknown"`."""
        from .shape import _plain

        out: dict[str, Any] = {}
        unknown = []
        for name in ("harness", "session_id", "agent_id", "cwd", "title", "version",
                     "started", "parent", "entrypoint", "labels", "codex_source", "meta",
                     "by_program"):
            value = getattr(self, name)
            if value is UNKNOWN:
                unknown.append(name)
            else:
                out[name] = _plain(value)
        if self.import_marks is not None:
            out["import_marks"] = self.import_marks.as_dict()
        if self.spawn is UNKNOWN:
            unknown.append("spawn")
        elif self.spawn is not None:
            out["spawn"] = self.spawn.as_dict()
        if self.session_row is not None:
            row = self.session_row
            out["session_row"] = {name: _plain(getattr(row, name))
                                  for name in row.__dataclass_fields__
                                  if getattr(row, name) is not UNKNOWN}
        if unknown:
            out["unknown"] = unknown
        return out


def _head_lines(handle: BinaryIO, end: int, lines: int = HEAD_LINES):
    """A file's first lines as written, up to `end` and the head's bounds."""
    handle.seek(0)
    offset = 0
    stop = min(end, HEAD_BYTES)
    for _ in range(lines):
        if offset >= stop:
            return
        data = handle.readline(min(end - offset, HEAD_BYTES))
        if not data:
            return
        offset += len(data)
        if not data.endswith(b"\n") and offset < end:
            return                       # a line longer than the head's bound
        yield data


def _head_entries(handle: BinaryIO, end: int, lines: int = HEAD_LINES):
    """The decoded entries of a file's first lines, up to `end` and the head's bounds."""
    for data in _head_lines(handle, end, lines):
        entry = claude.parse_line(data)
        if entry is not None:
            yield entry


def sidecar_labels(path: str | Path) -> dict[str, Any]:
    """A Claude subagent file's sidecar labels (`agent-<id>.meta.json` beside it): each
    None where the sidecar is missing, unreadable, or does not say. Never raises."""
    path = Path(path)
    labels: dict[str, Any] = {"agent_type": None, "description": None, "tool_use_id": None,
                              "spawn_depth": None, "parent_agent_id": None,
                              "workflow_id": (path.parent.name
                                              if WORKFLOW_DIR.match(path.parent.name)
                                              else None)}
    try:
        meta = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return labels
    if not isinstance(meta, dict):
        return labels
    for key, name in (("agentType", "agent_type"), ("description", "description"),
                      ("toolUseId", "tool_use_id"), ("parentAgentId", "parent_agent_id")):
        if isinstance(meta.get(key), str):
            labels[name] = meta[key]
    depth = meta.get("spawnDepth")
    if isinstance(depth, int) and not isinstance(depth, bool):
        labels["spawn_depth"] = depth
    return labels


def claude_header(source: Source, handle: BinaryIO, end: int) -> Header:
    """A Claude transcript's header from its head: the first `cwd`, `version`,
    `entrypoint` and `sessionId` the first lines write, the first time one of them is
    stamped with, and a subagent's sidecar. For a Cowork `audit.jsonl`, reads its
    `system/init` header instead."""
    from . import cowork

    if cowork.is_audit_source(source):
        return cowork.audit_header(source, handle, end)
    found: dict[str, Any] = {}
    for entry in _head_entries(handle, end):
        for key in ("cwd", "version", "entrypoint", "sessionId"):
            if key not in found and isinstance(entry.get(key), str):
                found[key] = entry[key]
        if "started" not in found:
            stamp = claude.parse_timestamp(entry.get("timestamp"))
            if stamp is not None:
                found["started"] = stamp
        if len(found) == 5:
            break
    session_id = source.session_id if source.session_id is not None else found.get(
        "sessionId", UNKNOWN)
    subagent = source.agent_id is not None
    return Header(harness=CLAUDE, session_id=session_id, agent_id=source.agent_id,
                  cwd=found.get("cwd", UNKNOWN), version=found.get("version", UNKNOWN),
                  started=found.get("started", UNKNOWN),
                  parent=session_id if subagent else None,
                  entrypoint=found.get("entrypoint", UNKNOWN),
                  labels=sidecar_labels(source.path) if subagent else None)


def claude_named_head(handle: BinaryIO, end: int) -> tuple[str | None, bool]:
    """One read of the first lines a header reads, for a Claude transcript's name:
    `(name, complete)`.

    `name` is the name those lines give the session: their newest `custom-title` line,
    or None when they hold none. A title Claude Code made up itself (`ai-title`) is not a
    name. A name written only past the head is not found here; it comes as a `title`
    marker among the records.

    `complete` is true when the head's bounds, not the file's end at `end`, stopped the
    read. Claude Code writes a transcript by adding lines at its end, and no transcript
    sessions has read had a line changed where it stood; on that, a complete head is
    taken to read the same as the file grows. One the file's end stopped can still gain
    lines, a name among them. A caller that keeps a head checks that the file is the
    same one and no smaller before it relies on this."""
    name = None
    count = size = 0
    for data in _head_lines(handle, end):
        count += 1
        size += len(data)
        if b'"custom-title"' not in data:
            continue
        entry = claude.parse_line(data)
        if (entry is not None and entry.get("type") == "custom-title"
                and isinstance(entry.get("customTitle"), str) and entry["customTitle"]):
            name = entry["customTitle"]
    return name, count >= HEAD_LINES or size >= HEAD_BYTES or size < end


def claude_head_name(handle: BinaryIO, end: int) -> str | None:
    """The name a Claude transcript's head gives its session, or None
    (`claude_named_head`)."""
    return claude_named_head(handle, end)[0]


#: The `session_meta` facts a Codex header carries in `meta`.
META_FACTS = ("timestamp", "history_mode", "originator", "cli_version", "source",
              "model_provider", "context_window", "forked_from_id")


def codex_head(handle: BinaryIO, end: int) -> codex.Head:
    """A rollout's head on an open handle: line 1's `session_meta` payload and the first
    turn id the first lines name (None when none of them does)."""
    meta = None
    for number, entry in enumerate(_head_entries(handle, end), start=1):
        payload = entry.get("payload")
        if not isinstance(payload, dict):
            continue
        if number == 1 and entry.get("type") == "session_meta":
            meta = payload
        turn = payload.get("turn_id")
        if isinstance(turn, str) and turn:
            return codex.Head(meta, turn)
    return codex.Head(meta, None)


def sessions_root_of(path: str | Path) -> Path | None:
    """The sessions root a rollout sits under (`<root>/YYYY/MM/DD/<file>`), or None."""
    parents = Path(path).parents
    return parents[3] if len(parents) > 3 else None


def codex_header(source: Source, head: codex.Head,
                 imports: codex.Imports | None = None) -> Header:
    """A Codex rollout's header from its head and the imports file (read beside the
    rollout's sessions root when not handed in)."""
    if imports is None:
        root = sessions_root_of(source.path)
        imports = (codex.read_imports(codex.imports_path(root)) if root is not None
                   else codex.Imports("", None, codex.IMPORTS_NOT_FOUND))
    meta = head.meta
    thread = source.session_id
    if thread is None and meta is not None:
        thread = meta.get("id") if isinstance(meta.get("id"), str) else None
    facts = None
    if meta is not None:
        facts = {name: meta[name] for name in META_FACTS if name in meta}
        facts["unlisted_keys"] = tuple(k for k in meta if k not in codex.META_KEYS)
    forked = meta.get("forked_from_id") if meta is not None else None
    spawn = codex.spawn_link(meta) if meta is not None else UNKNOWN
    started = claude.parse_timestamp(meta.get("timestamp")) if meta is not None else None
    if not isinstance(forked, str) and spawn is not None and spawn is not UNKNOWN:
        forked = spawn.parent_thread_id
    return Header(
        harness=CODEX, session_id=thread if thread is not None else UNKNOWN,
        agent_id=source.agent_id,
        cwd=meta.get("cwd", UNKNOWN) if meta is not None else UNKNOWN,
        version=meta.get("cli_version", UNKNOWN) if meta is not None else UNKNOWN,
        started=UNKNOWN if started is None else started,
        parent=forked if isinstance(forked, str) else None,
        codex_source=meta.get("source", UNKNOWN) if meta is not None else UNKNOWN,
        meta=facts, import_marks=codex.import_marks(head, imports, thread_id=thread),
        spawn=spawn)


def opencode_header(source: Source, row: Any) -> Header:
    """An OpenCode session's header from its row; with no row (a read of the database
    whole), a header naming the harness alone."""
    if row is None:
        return Header(harness=OPENCODE, session_id=source.session_id,
                      agent_id=source.agent_id)
    return Header(harness=OPENCODE, session_id=row.id,
                  agent_id=row.id if row.parent_id is not None else None,
                  cwd=row.work_dir, title=row.title, version=row.version,
                  started=UNKNOWN if row.time_created is None else row.time_created,
                  parent=row.parent_id, session_row=row)


def grok_header(source: Source, handle: BinaryIO, end: int) -> Header:
    """A Grok session's header from `summary.json` beside its updates file."""
    del handle, end
    try:
        summary = json.loads(Path(source.path).with_name("summary.json").read_text(
            encoding="utf-8"))
    except (OSError, ValueError):
        summary = None
    if not isinstance(summary, dict):
        return Header(harness=GROK, session_id=source.session_id,
                      agent_id=source.agent_id)
    info = summary.get("info") if isinstance(summary.get("info"), dict) else {}
    title = summary.get("generated_title") or summary.get("session_summary", UNKNOWN)
    started = claude.parse_timestamp(summary.get("created_at"))
    extra_keys = ("session_kind", "agent_name", "current_model_id", "reasoning_effort",
                  "updated_at", "last_active_at")
    extra = {key: summary[key] for key in extra_keys if key in summary}
    return Header(harness=GROK, session_id=source.session_id, agent_id=source.agent_id,
                  cwd=info.get("cwd", UNKNOWN), title=title,
                  started=started if started is not None else UNKNOWN,
                  by_program=True if summary.get("session_kind") == "headless" else None,
                  extra=extra)


def simple_header(source: Source, handle: BinaryIO, end: int) -> Header:
    """A Muse or Antigravity file's identity and first recorded time."""
    started = None
    for data in _head_lines(handle, end):
        try:
            entry = json.loads(data)
        except (UnicodeDecodeError, ValueError):
            continue
        if not isinstance(entry, dict):
            continue
        key = "recorded_at" if source.harness == MUSE else "created_at"
        started = claude.parse_timestamp(entry.get(key))
        if started is not None:
            break
    return Header(harness=source.harness, session_id=source.session_id,
                  agent_id=source.agent_id,
                  started=started if started is not None else UNKNOWN)


def pi_header(source: Source, handle: BinaryIO, end: int) -> Header:
    """A Pi session file's header from its line 1 (`pi.head`); a file whose head can't be
    read (no header, a newer format) gives a header naming the harness and ids alone."""
    head = pi.head(handle, end)
    if head.unreadable is not None:
        return Header(harness=pi.PI, session_id=source.session_id,
                      agent_id=source.agent_id)
    extra: dict[str, Any] = {"format_version": head.version}
    if head.parent_session is not None:
        extra["parent_session"] = head.parent_session
    return Header(harness=pi.PI,
                  session_id=(source.session_id if source.session_id is not None
                              else head.session_id),
                  agent_id=source.agent_id, cwd=head.cwd, started=head.started,
                  parent=head.parent, extra=extra)


def file_header(source: Source, handle: BinaryIO, end: int) -> Header:
    """The header of a Claude or Codex file, read from its head on `handle` up to
    `end`."""
    try:
        reader = FILE_HEADERS[source.harness]
    except KeyError:
        raise ValueError(f"{source.harness!r} is not a harness sessions reads") from None
    if reader is None:
        raise ValueError("OpenCode headers come from database rows")
    return reader(source, handle, end)


def _codex_file_header(source: Source, handle: BinaryIO, end: int) -> Header:
    return codex_header(source, codex_head(handle, end))


#: The file-header reader for each harness; OpenCode reads a database row instead.
FILE_HEADERS = {CLAUDE: claude_header, CODEX: _codex_file_header, OPENCODE: None,
                MUSE: simple_header, GROK: grok_header, ANTIGRAVITY: simple_header,
                PI: pi_header}


# --- the roots ------------------------------------------------------------------------------

#: The config key that names each harness's root.
ROOT_KEYS = {CLAUDE: "claude.projects", CODEX: "codex.sessions",
             OPENCODE: "opencode.database", MUSE: "muse.sessions",
             GROK: "grok.sessions", ANTIGRAVITY: "antigravity.sessions",
             PI: "pi.root"}
#: The built-in rows' home variables whose presence `root_origin` reports.
CLAUDE_HOME_ENV = harness_table.built_in()["claude"].own_dir_env
CODEX_HOME_ENV = harness_table.built_in()["codex"].own_dir_env
PI_HOME_ENV = harness_table.built_in()["pi"].own_dir_env


def _home(env: Mapping[str, str]) -> str:
    return env.get("HOME") or str(Path.home())


def _os_home(env: Mapping[str, str]) -> str:
    """The home as Grok and Pi find it: `USERPROFILE` on Windows, else `HOME`, from `env`;
    else this account's."""
    return env.get("USERPROFILE" if sys.platform == "win32" else "HOME") or str(Path.home())


def _expand(value: str, home: str) -> Path:
    if value == "~" or value.startswith("~/"):
        value = home + value[1:]
    return Path(value)


def codex_root(env: Mapping[str, str] | None = None) -> Path:
    """Codex's sessions root: `${CODEX_HOME:-~/.codex}/sessions` over `environ`. With
    None, config `codex.sessions` when it is set, else the rule over this process's
    environment. Raises `moxi.config.ConfigError` when the config file cannot be read."""
    if env is None:
        configured = _configured(CODEX)
        if configured is not None:
            return configured
        env = os.environ
    base = harness_table.own_dir(CODEX, env)
    assert base is not None
    return base / "sessions"


def opencode_root(env: Mapping[str, str] | None = None) -> Path:
    """OpenCode's database: `${XDG_DATA_HOME:-~/.local/share}/opencode/opencode.db` over
    `environ`. With None, config `opencode.database` when it is set, else the rule over
    this process's environment. A caller that knows the database its OpenCode server uses
    (`opencode db path` under the server's environment) hands that in instead."""
    if env is None:
        configured = _configured(OPENCODE)
        if configured is not None:
            return configured
        env = os.environ
    home = _home(env)
    data = env.get("XDG_DATA_HOME")
    base = _expand(data, home) if data else Path(home) / ".local" / "share"
    return base / "opencode" / "opencode.db"


def grok_root(env: Mapping[str, str] | None = None) -> Path:
    """Grok's sessions root from `GROK_HOME`, else its platform home."""
    if env is None:
        configured = _configured(GROK)
        if configured is not None:
            return configured
        env = os.environ
    home = _os_home(env)
    base = env.get("GROK_HOME")
    return (_expand(base, home) if base else Path(home) / ".grok") / "sessions"


def muse_root(env: Mapping[str, str] | None = None) -> Path:
    """Muse's sessions root below the XDG data root."""
    if env is None:
        configured = _configured(MUSE)
        if configured is not None:
            return configured
        env = os.environ
    home = _home(env)
    data = env.get("XDG_DATA_HOME")
    base = _expand(data, home) if data else Path(home) / ".local" / "share"
    return base / "muse" / "sessions"


def antigravity_root(env: Mapping[str, str] | None = None) -> Path:
    """Antigravity's session root below its harness home."""
    if env is None:
        configured = _configured(ANTIGRAVITY)
        if configured is not None:
            return configured
        env = os.environ
    base = harness_table.own_dir(ANTIGRAVITY, env)
    if base is not None:
        return base
    return Path(_home(env)) / ".gemini" / "antigravity-cli"


#: A Git Bash, MSYS, Cygwin or WSL drive path, which Pi reads on Windows as the drive's.
_PI_SHELL_DRIVE = re.compile(r"/(?:mnt/|cygdrive/)?([a-z])(?:/(.*))?", re.IGNORECASE)


def _pi_normalized(value: str, *, windows: bool) -> str | None:
    """`value` as Pi's `normalizePath` makes it, a leading `~` left for the caller: on
    Windows a Git Bash, MSYS, Cygwin or WSL drive path (`/c/x`, `/mnt/c/x`,
    `/cygdrive/c/x`) made `C:\\x`; a `file://` URL made its path. None for a URL Pi can't
    make a path of."""
    if windows and value.startswith("/") and not value.startswith("//") \
            and "\\" not in value:
        found = _PI_SHELL_DRIVE.fullmatch(value)
        if found:
            value = found[1].upper() + ":\\" + (found[2] or "").replace("/", "\\")
    if value.startswith("file://"):
        return _pi_file_path(value[len("file://"):], windows=windows)
    return value


#: What Node's URL parser drops from a URL's end: a control character or a space.
_URL_TRAILING = "".join(map(chr, range(0x21)))
#: A host Node's URL parser refuses: one holding a forbidden domain code point.
_URL_BAD_HOST = re.compile(r"[\x00-\x20\x7f#%/:<>?@\[\\\]^|]")
#: A Windows drive letter as a URL reads one, `C:` or `C|`.
_URL_DRIVE = re.compile(r"[a-zA-Z][:|]")


def _url_host(given: str) -> str | None:
    """A `file:` URL's host as Node's URL parser reads it: percent escapes decoded, a name
    mapped to lower-case ASCII (IDNA), `localhost` read as no host; None where the parser
    refuses it."""
    if not given:
        return ""
    if given.startswith("["):
        return given.lower() if given.endswith("]") else None
    try:
        host = urllib.parse.unquote_to_bytes(given).decode("utf-8")
        host = (host if host.isascii() else host.encode("idna").decode("ascii")).lower()
    except UnicodeError:
        return None
    if not host or _URL_BAD_HOST.search(host):
        return None
    return "" if host == "localhost" else host


def _pi_file_path(rest: str, *, windows: bool) -> str | None:
    """The path a `file://` URL names, given what follows `file://`, as Node reads it.
    First its URL parser: a trailing control character or space dropped, every tab, LF
    and CR removed, a backslash a separator on every system, the host read by `_url_host`
    or, when it is a drive letter, taken as the path's first segment, and `.` and `..`
    segments (escaped too) removed, never past a leading drive. Then `fileURLToPath`:
    percent escapes decoded, on Windows a host a share. None where Node refuses the URL (a
    host off Windows, an escaped separator or a bad escape, on Windows a path with no drive
    and no host)."""
    rest = re.sub(r"[\t\n\r]", "", rest.rstrip(_URL_TRAILING)).replace("\\", "/")
    rest = re.split(r"[?#]", rest, maxsplit=1)[0]
    host, slash, path = rest.partition("/")
    if _URL_DRIVE.fullmatch(host):
        host, path = "", host + slash + path
    else:
        host = _url_host(host)
        if host is None:
            return None
    segments: list[str] = []
    parts = path.split("/")
    for n, part in enumerate(parts):
        last = n == len(parts) - 1
        if part.lower() in ("..", ".%2e", "%2e.", "%2e%2e"):
            if segments and not (len(segments) == 1
                                 and re.fullmatch(r"[a-zA-Z]:", segments[0])):
                segments.pop()
            if last:
                segments.append("")
        elif part.lower() in (".", "%2e"):
            if last:
                segments.append("")
        else:
            if not segments and _URL_DRIVE.fullmatch(part):
                part = part[0] + ":"
            segments.append(part)
    path = "/" + "/".join(segments)
    if not windows and host:
        return None
    bad = r"%(?![0-9a-fA-F]{2})|%2[fF]|%5[cC]" if windows else r"%(?![0-9a-fA-F]{2})|%2[fF]"
    if re.search(bad, path):
        return None
    try:
        path = urllib.parse.unquote(path, errors="strict")
    except UnicodeDecodeError:
        return None
    if not windows:
        return path
    path = path.replace("/", "\\")
    if host:
        return "\\\\" + host + path
    return path[1:] if re.match(r"\\[a-zA-Z]:", path) else None


def _pi_placed(value: str, env: Mapping[str, str]) -> Path:
    """A session folder as Pi places it (`_pi_normalized`), a leading `~` (`~/`, and `~\\`
    on Windows) under the home `env` names as Pi finds it (`_os_home`); a URL Pi can't make
    a path of is taken as given."""
    windows = sys.platform == "win32"
    normalized = _pi_normalized(value, windows=windows)
    if normalized is not None:
        value = normalized
    if value == "~" or value.startswith(("~/", "~\\") if windows else "~/"):
        home = _os_home(env)
        if len(value) > 1 and home.endswith(("/", "\\")):
            home = home[:-1]
        value = home + value[1:]
    return Path(value)


def _pi_settings_dir(agent_dir: Path) -> str | None:
    """The `sessionDir` of `<agent_dir>/settings.json` when it is a non-empty string; None
    for a file that is missing, unreadable, not JSON or not an object, or for any other
    `sessionDir`. A byte-order mark is read past, as Pi reads it. Never raises."""
    try:
        settings = json.loads((agent_dir / "settings.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(settings, dict):
        return None
    found = settings.get("sessionDir")
    return found if isinstance(found, str) and found else None


def pi_root(env: Mapping[str, str] | None = None) -> Path:
    """Pi's sessions root: `PI_CODING_AGENT_SESSION_DIR` when it is set and not empty, else
    the `sessionDir` of the `settings.json` in Pi's agent folder (`moxi.harnesses.own_dir`
    of `pi`) when that is a non-empty string, else `<agent folder>/sessions`, over `env`;
    the variable and `sessionDir` are placed as Pi places them (`_pi_placed`): a leading
    `~` under `env`'s home, a `file://` URL as its path and, on Windows, a Git Bash or WSL
    drive path as the drive's. With None, config `pi.root` when it is set, else the rule
    over this process's environment. A project's own Pi settings are not read. Raises
    `moxi.config.ConfigError` when the config file cannot be read."""
    if env is None:
        from .settings import configured

        found = configured("pi.root")
        if found is not None:
            return found
        env = os.environ
    named = env.get("PI_CODING_AGENT_SESSION_DIR")
    if named:
        return _pi_placed(named, env)
    agent_dir = harness_table.own_dir(pi.PI, env)
    assert agent_dir is not None  # the core's row ships a default folder
    named = _pi_settings_dir(agent_dir)
    if named is not None:
        return _pi_placed(named, env)
    return agent_dir / "sessions"


def pi_session_dir(work_dir: str, env: Mapping[str, str] | None = None) -> Path:
    """The folder Pi itself looks in for the id `pi --session` is given when it runs in
    `work_dir`: the session folder `PI_CODING_AGENT_SESSION_DIR` or Pi's own `sessionDir`
    setting names, else `<agent folder>/sessions/--<work_dir>--`, placed as `pi_root`
    places them, over `env` (this process's environment with None). Sessions' own
    `pi.root` is not read: Pi doesn't look there. Never raises."""
    env = os.environ if env is None else env
    found = pi_root(env)
    agent_dir = harness_table.own_dir(pi.PI, env)
    assert agent_dir is not None  # the core's row ships a default folder
    if env.get("PI_CODING_AGENT_SESSION_DIR") or _pi_settings_dir(agent_dir) is not None:
        return found
    return found / pi.cwd_dir_name(work_dir)


def root(harness: str, env: Mapping[str, str] | None = None) -> Path:
    """The harness's root (see `claude.projects_root`, `codex_root`, `opencode_root`,
    `pi_root`)."""
    if harness == CLAUDE:
        return claude.projects_root(env)
    if harness == CODEX:
        return codex_root(env)
    if harness == OPENCODE:
        return opencode_root(env)
    if harness == MUSE:
        return muse_root(env)
    if harness == GROK:
        return grok_root(env)
    if harness == ANTIGRAVITY:
        return antigravity_root(env)
    if harness == PI:
        return pi_root(env)
    raise ValueError(f"{harness!r} is not a harness sessions reads")


def _configured(harness: str) -> Path | None:
    from .settings import configured

    return configured(ROOT_KEYS[harness])


@dataclass(frozen=True)
class RootOrigin:
    """A harness's root, where it came from (`config`, `environment` or `default`), the
    detail in words, and whether a config key names it."""

    harness: str
    path: Path
    source: str
    detail: str

    @property
    def configured(self) -> bool:
        return self.source == "config"

    def as_dict(self) -> dict[str, str]:
        return {"harness": self.harness, "root": str(self.path), "source": self.source,
                "detail": self.detail}


def root_origin(harness: str) -> RootOrigin:
    """The root a read with no root of its own uses, and where it came from. Raises
    `moxi.config.ConfigError` when the config file cannot be read."""
    from .settings import current

    settings = current()
    key = ROOT_KEYS[harness]
    path = root(harness)
    if settings[key] is not None:
        return RootOrigin(harness, path, "config", f"{key} in {settings.file}")
    if harness == CLAUDE:
        if os.environ.get(CLAUDE_HOME_ENV):
            return RootOrigin(harness, path, "environment", f"{CLAUDE_HOME_ENV}/projects")
        return RootOrigin(harness, path, "default",
                          f"~/.claude/projects ({CLAUDE_HOME_ENV} is unset)")
    if harness == CODEX:
        if os.environ.get(CODEX_HOME_ENV):
            return RootOrigin(harness, path, "environment", f"{CODEX_HOME_ENV}/sessions")
        return RootOrigin(harness, path, "default",
                          f"~/.codex/sessions ({CODEX_HOME_ENV} is unset)")
    if harness == GROK:
        if os.environ.get("GROK_HOME"):
            return RootOrigin(harness, path, "environment", "GROK_HOME/sessions")
        default = "%USERPROFILE%/.grok/sessions" if sys.platform == "win32" \
            else "~/.grok/sessions"
        return RootOrigin(harness, path, "default", f"{default} (GROK_HOME is unset)")
    if harness == MUSE:
        if os.environ.get("XDG_DATA_HOME"):
            return RootOrigin(harness, path, "environment",
                              "XDG_DATA_HOME/muse/sessions")
        return RootOrigin(harness, path, "default", "~/.local/share/muse/sessions")
    if harness == ANTIGRAVITY:
        return RootOrigin(harness, path, "default", "~/.gemini/antigravity-cli")
    if harness == PI:
        return _pi_origin(path)
    if os.environ.get("XDG_DATA_HOME"):
        return RootOrigin(harness, path, "environment",
                          "XDG_DATA_HOME/opencode/opencode.db")
    return RootOrigin(harness, path, "default",
                      "~/.local/share/opencode/opencode.db (XDG_DATA_HOME is unset)")


def _pi_origin(path: Path) -> RootOrigin:
    """Where Pi's root came from when sessions' config doesn't name it, in `pi_root`'s
    order. Pi's own `sessionDir` setting is Pi's default rule, so its source is
    `default`."""
    if os.environ.get("PI_CODING_AGENT_SESSION_DIR"):
        return RootOrigin(PI, path, "environment", "PI_CODING_AGENT_SESSION_DIR")
    agent_dir = harness_table.own_dir(PI, os.environ)
    assert agent_dir is not None  # the core's row ships a default folder
    if _pi_settings_dir(agent_dir) is not None:
        return RootOrigin(PI, path, "default",
                          f"sessionDir in {agent_dir / 'settings.json'}")
    if os.environ.get(PI_HOME_ENV):
        return RootOrigin(PI, path, "environment", f"{PI_HOME_ENV}/sessions")
    default = "%USERPROFILE%/.pi/agent/sessions" if sys.platform == "win32" \
        else "~/.pi/agent/sessions"
    return RootOrigin(PI, path, "default", f"{default} ({PI_HOME_ENV} is unset)")


#: Each root kind (`held_in`): where sessions holds a harness's sessions.
LIVE = "live"
COWORK = "cowork"
CLOUD = "cloud"
UPLOADED = "uploaded"
ARCHIVE = "archive"
HELD_IN = (LIVE, COWORK, CLOUD, UPLOADED, ARCHIVE)


@dataclass(frozen=True)
class HarnessRoot:
    """One root sessions reads a harness's sessions from, and its kind (`held_in`)."""

    path: Path
    held_in: str

    def as_dict(self) -> dict[str, str]:
        return {"root": str(self.path), "held_in": self.held_in}


def _norm_path(path: str | os.PathLike) -> str:
    return os.path.normpath(os.fspath(path))


def _roots_of(harness: str, env: Mapping[str, str] | None = None, *,
              existing_cowork_only: bool = True) -> tuple[HarnessRoot, ...]:
    from . import archives, cowork

    if harness not in HARNESSES:
        raise ValueError(f"{harness!r} is not a harness sessions reads")
    ordered: list[HarnessRoot] = [HarnessRoot(root(harness, env), LIVE)]
    seen: set[str] = {_norm_path(ordered[0].path)}
    if harness == CLAUDE:
        from .settings import claude_account_dirs

        roots_env = os.environ if env is None else env
        home = _home(roots_env)
        for account_dir in claude_account_dirs():
            account_root = _expand(account_dir, home) / "projects"
            key = _norm_path(account_root)
            if key not in seen:
                seen.add(key)
                ordered.append(HarnessRoot(account_root, LIVE))
        cowork_roots = (cowork.cowork_dirs(env) if existing_cowork_only
                        else cowork.cowork_candidate_dirs(env))
        for cowork_root in cowork_roots:
            key = _norm_path(cowork_root)
            if key not in seen:
                seen.add(key)
                ordered.append(HarnessRoot(cowork_root, COWORK))
    for archive_dir in archives.archive_dirs(harness):
        key = _norm_path(archive_dir)
        if key not in seen:
            seen.add(key)
            ordered.append(HarnessRoot(Path(archive_dir), ARCHIVE))
    return tuple(ordered)


def roots(harness: str, env: Mapping[str, str] | None = None) -> tuple[HarnessRoot, ...]:
    """Every root sessions reads `harness` from, in shadowing order, testing nothing:

    * `claude`: the reading process's live root; each other configured account's live
      root; each existing Cowork root when `cowork.enabled` is true; each archive folder.
    * `codex`: live root; each archive folder.
    * `opencode`: live database.

    Raises `ValueError` for an unknown harness, and `moxi.config.ConfigError` when
    sessions' config cannot be read.
    """
    return _roots_of(harness, env, existing_cowork_only=True)


def root_kind(harness: str, path: str | os.PathLike,
              env: Mapping[str, str] | None = None) -> str:
    """The `held_in` kind of `path` for `harness`: the matching entry's kind when `path`
    is one of `roots(harness)`, by its text or as the real path of a root that is not an
    archive folder, else `live` (a plain harness root). `path` itself is compared by its
    text alone, never resolved, so comparing touches neither it nor an archive folder."""
    from moxi.config import ConfigError

    try:
        known = roots(harness, env)
    except ConfigError:
        return LIVE
    wanted = _norm_path(path)
    for item in known:
        if _norm_path(item.path) == wanted:
            return item.held_in
    for item in known:
        if item.held_in == ARCHIVE:
            continue
        try:
            if os.path.realpath(item.path) == wanted:
                return item.held_in
        except OSError:
            continue
    return LIVE


__all__ = ["HEAD_LINES", "HEAD_BYTES", "Source", "Header", "unpack", "sidecar_labels",
           "file_header", "claude_header", "claude_head_name", "claude_named_head",
           "codex_header", "codex_head", "opencode_header",
           "codex_root", "opencode_root", "muse_root", "grok_root", "antigravity_root",
           "pi_root", "pi_session_dir", "grok_header", "pi_header", "simple_header",
           "root",
           "root_origin", "RootOrigin", "ROOT_KEYS", "FILE_HEADERS",
           "LIVE", "COWORK", "CLOUD", "UPLOADED", "ARCHIVE", "HELD_IN",
           "HarnessRoot", "roots", "root_kind"]
