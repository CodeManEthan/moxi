"""What a read names and what it returns beside its records: `Source`, `Header`, the roots.

A `Source` names one record store unit: a Claude Code transcript or subagent file, a Codex
rollout, OpenCode's database (with the session read in it), or one agent's lines in a
Copilot session's file. A `Header` holds the
session facts a read found beside its records, taken from the same snapshot as them.

**The roots.** Each harness has one root a read starts from when its caller hands none in:
Claude Code's projects root, Codex's sessions root and OpenCode's database. Each is the
config key that names it when one does, else the harness's own default over the
environment the caller hands in (this process's when it hands in none). Each configured
account in the core `accounts` list adds the root the harness uses under that account's
environment. No reader reaches a root its caller did not give or configure. Pi's root is
read by `pi_root`, from config `pi.root` or Pi's own rule, and Copilot's by
`copilot_root`, from config `copilot.sessions` or `${COPILOT_HOME:-~/.copilot}/session-state`.

**The cut list.** When sessions' config names a cut list (`cut_list`,
`moxi_sessions.cutlist`), past sessions are read only from it: `roots()` gives the
folders its entries were listed under, as roots of kind `cut`, and `unpack` stops every
read of a source at its entry's byte, reading the entry's archive copy when the live file
no longer checks out. A source the list doesn't hold, or whose entry no longer checks
out, is refused as `Unreadable` with why, never read past its byte or whole.
`configured_cut` reads the list once per change of its file, and `check_cut` checks
entries, testing an archive folder's answer (`archives.archive_answers`) before it opens
a file there.
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO, NamedTuple

from moxi import accounts as moxi_accounts
from moxi import archives as moxi_archives
from moxi import harnesses as harness_table
from moxi import paths as moxi_paths
from moxi.config import ConfigError

from . import claude, codex, copilot, grok, pi
from .errors import Unreadable
from . import chat
from .shape import (ANTIGRAVITY, CHAT, CLAUDE, CODEX, COPILOT, GROK, HARNESSES, MUSE, OPENCODE,
                    PI, UNKNOWN)

#: How far a header looks into a file's head for its facts: the first lines, up to this
#: many lines and this many bytes. A fact not written there is unknown.
HEAD_LINES = 64
HEAD_BYTES = 262144

#: A workflow agent's directory under a session's `subagents/workflows/`.
WORKFLOW_DIR = re.compile(r"^wf_[A-Za-z0-9_-]+$")


class Source(NamedTuple):
    """One record store unit: `(harness, path, session_id, agent_id)`.

    `path` is the file, or OpenCode's database. `session_id` is the session the records
    belong to (a Claude or Muse subagent's file carries its parent session's id; None
    reads an OpenCode database whole in `records_since`). `agent_id` is the subagent's id
    for a subagent's file (a Muse helper's `subagent_id`), an OpenCode child session or a
    Grok helper session (its own session id), else None. A Copilot helper has no file of
    its own: its source is its session's file, with the session's id and the helper's
    `agentId` as `agent_id`, and a read of it gives that helper's lines alone, as a read
    of the session (`agent_id` None) gives the main agent's alone.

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
    no bound. Raises ValueError for anything else, or a harness sessions does not read.

    While sessions' config names a cut list, the bound is never past the source's entry's
    byte, and the source read is the file that entry checks out at (the live file, else
    its archive copy). A source the list doesn't hold, an entry that no longer checks
    out, and a list that can't be read raise `Unreadable` with why."""
    source, bound = plain_unpack(item)
    try:
        cut = configured_cut()
    except ConfigError as exc:
        raise Unreadable(str(exc)) from None
    if cut is None:
        return source, bound
    entry = cut.entry_for(source)
    if entry is None:
        raise Unreadable(cut.not_held(source.path))
    check = check_cut([entry])[entry]
    if check.reason is not None:
        raise Unreadable(check.reason)
    return (source._replace(path=check.path),
            entry.byte if bound is None else min(bound, entry.byte))


def plain_unpack(item: Any) -> tuple[Source, int | None]:
    """`unpack` with no cut list read: the source and bound as `item` carries them."""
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
      `tool_use_id`, `spawn_depth`, `parent_agent_id`, `workflow_id`, `plugin_steered`),
      None for a main transcript. A sidecar that cannot be read costs its labels (each
      None), not the read.
    * Codex: `codex_source` (line 1's `source`), `meta` (line 1's `session_meta` facts),
      `import_marks` (`codex.ImportMarks`) and `spawn`, the spawn link line 1 names for a
      thread another thread spawned (`codex.SpawnLink`: parent thread, depth, agent path,
      nickname and role), None for a thread no thread spawned, `UNKNOWN` with no line 1.
    * OpenCode: `session_row` (`opencode.SessionRow`).
    * Pi: from the file's line 1, `cwd`, `started` and, for a fork, `parent` (the parent
      session's id); `version` stays `UNKNOWN`, since line 1 writes the session format's
      version, not Pi's; `extra` holds that format version as "format_version" and,
      for a fork, the parent's file as line 1 names it as "parent_session".
    * Copilot: see `copilot_header`; a helper's header has its session as `parent`.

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
    None where the sidecar is missing, unreadable, or does not say. `plugin_steered` is
    the sidecar's `pluginSteered` when it is a boolean: Claude Code writes `true` for a
    subagent a plugin started. Never raises."""
    path = Path(path)
    labels: dict[str, Any] = {"agent_type": None, "description": None, "tool_use_id": None,
                              "spawn_depth": None, "parent_agent_id": None,
                              "workflow_id": (path.parent.name
                                              if WORKFLOW_DIR.match(path.parent.name)
                                              else None),
                              "plugin_steered": None}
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
    if isinstance(meta.get("pluginSteered"), bool):
        labels["plugin_steered"] = meta["pluginSteered"]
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


def copilot_header(source: Source, handle: BinaryIO, end: int) -> Header:
    """A Copilot session's header from its `session.start` line, among the file's first
    lines: the session id, cwd, start time and Copilot's version (the line's own format
    version as "format_version" in `extra`), and the title `workspace.yaml` beside the
    file names (`copilot.workspace_name`). A helper's header has the session as its
    `parent`."""
    found: dict[str, Any] = {}
    for entry in _head_entries(handle, end):
        data = entry.get("data")
        if entry.get("type") != "session.start" or not isinstance(data, dict):
            continue
        context = data.get("context") if isinstance(data.get("context"), dict) else {}
        for key, name in (("sessionId", "session_id"), ("copilotVersion", "version")):
            if isinstance(data.get(key), str) and data[key]:
                found[name] = data[key]
        if isinstance(context.get("cwd"), str) and context["cwd"]:
            found["cwd"] = context["cwd"]
        started = claude.parse_timestamp(data.get("startTime"))
        if started is not None:
            found["started"] = started
        if isinstance(data.get("version"), int) and not isinstance(data["version"], bool):
            found["format_version"] = data["version"]
        break
    title = copilot.workspace_name(Path(source.path).parent)
    session_id = found.get("session_id", source.session_id)
    extra = ({"format_version": found["format_version"]}
             if "format_version" in found else {})
    return Header(harness=copilot.COPILOT, session_id=session_id,
                  agent_id=source.agent_id, cwd=found.get("cwd", UNKNOWN),
                  title=title if title is not None else UNKNOWN,
                  version=found.get("version", UNKNOWN),
                  started=found.get("started", UNKNOWN),
                  parent=session_id if source.agent_id is not None else None,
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


def muse_header(source: Source, handle: BinaryIO, end: int) -> Header:
    """A Muse session's header from its head: the opened line's session id and
    workspace kind, the route facts' cwd or, where they give none, the metadata line's
    workspace root, the metadata line's version and model facts, the first envelope's
    time, and an automatic name as the title."""
    found: dict[str, Any] = {}
    extra: dict[str, Any] = {}
    for entry in _head_entries(handle, end):
        if "started" not in found:
            stamp = entry.get("recorded_at")
            when = (stamp / 1_000_000 if isinstance(stamp, (int, float))
                    and not isinstance(stamp, bool)
                    else claude.parse_timestamp(stamp))
            if when is not None:
                found["started"] = when
        payload = entry.get("payload")
        if not isinstance(payload, dict):
            continue
        payload_type = entry.get("payload_type")
        record = payload.get("record") if isinstance(payload.get("record"), dict) \
            else {}
        if payload_type == "session.opened.observed":
            if isinstance(record.get("session_id"), str):
                found["session_id"] = record["session_id"]
            if "workspace_kind" in record:
                extra["workspace_kind"] = record["workspace_kind"]
        elif payload_type == "runtime.session.route_facts":
            if isinstance(record.get("cwd"), str):
                found["cwd"] = record["cwd"]
        elif payload_type == "runtime.session.metadata":
            build = record.get("build") if isinstance(record.get("build"), dict) \
                else {}
            if isinstance(build.get("semver"), str):
                found["version"] = build["semver"]
            for key in ("model_id", "provider_id", "workspace_root"):
                if key in record:
                    extra[key] = record[key]
        elif payload_type == "session.name.changed":
            if payload.get("source") == "automatic" \
                    and isinstance(payload.get("new_name"), str):
                found["title"] = payload["new_name"]
    workspace_root = extra.get("workspace_root")
    if "cwd" not in found and isinstance(workspace_root, str) and workspace_root:
        found["cwd"] = workspace_root
    return Header(harness=MUSE,
                  session_id=found.get("session_id", source.session_id),
                  agent_id=source.agent_id, cwd=found.get("cwd", UNKNOWN),
                  title=found.get("title", UNKNOWN),
                  version=found.get("version", UNKNOWN),
                  started=found.get("started", UNKNOWN), extra=extra)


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


def chat_header(source: Source, handle: BinaryIO, end: int) -> Header:
    """The first line's title, app and creation time."""
    meta = chat.head(handle.readline(end))
    if meta is None:
        return Header(harness=CHAT, session_id=source.session_id, cwd=None)
    return Header(harness=CHAT, session_id=source.session_id, cwd=None, title=meta.get("title"),
                  started=claude.parse_timestamp(meta["created_at"]),
                  extra={"app": meta["app"]})


def _codex_file_header(source: Source, handle: BinaryIO, end: int) -> Header:
    return codex_header(source, codex_head(handle, end))


#: The file-header reader for each harness; OpenCode reads a database row instead.
FILE_HEADERS = {CLAUDE: claude_header, CODEX: _codex_file_header, OPENCODE: None,
                MUSE: muse_header, GROK: grok_header, ANTIGRAVITY: simple_header,
                PI: pi_header, COPILOT: copilot_header, CHAT: chat_header}


# --- the roots ------------------------------------------------------------------------------

#: The config key that names each harness's root.
ROOT_KEYS = {CHAT: None, CLAUDE: "claude.projects", CODEX: "codex.sessions",
             OPENCODE: "opencode.database", MUSE: "muse.sessions",
             GROK: "grok.sessions", ANTIGRAVITY: "antigravity.sessions",
             PI: "pi.root", COPILOT: "copilot.sessions"}
#: The built-in rows' home variables whose presence `root_origin` reports.
CLAUDE_HOME_ENV = harness_table.built_in()["claude"].own_dir_env
CODEX_HOME_ENV = harness_table.built_in()["codex"].own_dir_env
PI_HOME_ENV = harness_table.built_in()["pi"].own_dir_env


def _home(env: Mapping[str, str]) -> str:
    return env.get("HOME") or str(Path.home())


def _os_home(env: Mapping[str, str]) -> str:
    """The home as Grok finds it: `USERPROFILE` on Windows, else `HOME`, from `env`;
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


def copilot_root(env: Mapping[str, str] | None = None) -> Path:
    """Copilot's sessions root: `session-state` in `COPILOT_HOME` when that is set and not
    empty, else in `.copilot` in the home (`USERPROFILE` on Windows, else `HOME`), over
    `env`. With None, config `copilot.sessions` when it is set, else the rule over this
    process's environment."""
    if env is None:
        configured = _configured(COPILOT)
        if configured is not None:
            return configured
        env = os.environ
    home = _os_home(env)
    base = env.get("COPILOT_HOME")
    return (_expand(base, home) if base else Path(home) / ".copilot") / copilot.STATE_DIR


def muse_root(env: Mapping[str, str] | None = None) -> Path:
    """Muse's sessions root: `MUSE_SESSIONS_DIR` when it is set, else below the XDG
    data root."""
    if env is None:
        configured = _configured(MUSE)
        if configured is not None:
            return configured
        env = os.environ
    home = _home(env)
    named = env.get("MUSE_SESSIONS_DIR")
    if named:
        return _expand(named, home)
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


class _PiFound(NamedTuple):
    """Pi's sessions root over an env (`_pi_found`): the folder, what named it (a
    variable, `sessionDir in <file>`, or "" for the default agent folder), why the core's
    reader can't place it (None when it can), and whether a session folder was named
    (`PI_CODING_AGENT_SESSION_DIR` or Pi's `sessionDir` setting) rather than the agent
    folder's `sessions`."""

    path: Path
    named_by: str
    unplaced: str | None
    is_session_dir: bool


def _pi_placed(value: str, env: Mapping[str, str]) -> tuple[Path, str | None]:
    """A session folder as Pi places it (`moxi.paths.pi_path`), and None; or, where the
    core's reader can't place it, the value as given and why."""
    try:
        return Path(moxi_paths.pi_path(value, env)), None
    except LookupError as exc:
        return Path(value), str(exc)


def _pi_found(env: Mapping[str, str]) -> _PiFound:
    """Pi's own rule for its sessions root over `env` (see `pi_root`). Never raises for a
    folder the core's reader can't place: that one is taken as given, and `unplaced` says
    why."""
    named = env.get("PI_CODING_AGENT_SESSION_DIR")
    if named:
        path, unplaced = _pi_placed(named, env)
        return _PiFound(path, "PI_CODING_AGENT_SESSION_DIR", unplaced, is_session_dir=True)
    agent_named = PI_HOME_ENV if env.get(PI_HOME_ENV) else ""
    try:
        agent_dir = moxi_paths.pi_agent_dir(env)
    except LookupError as exc:
        given = env.get(PI_HOME_ENV) or harness_table.built_in()[pi.PI].own_dir
        return _PiFound(Path(given) / "sessions", agent_named, str(exc),
                        is_session_dir=False)
    named = _pi_settings_dir(agent_dir)
    if named is not None:
        path, unplaced = _pi_placed(named, env)
        return _PiFound(path, f"sessionDir in {agent_dir / 'settings.json'}", unplaced,
                        is_session_dir=True)
    return _PiFound(agent_dir / "sessions", agent_named, None, is_session_dir=False)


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
    the `sessionDir` of the `settings.json` in Pi's agent folder (`moxi.paths.pi_agent_dir`)
    when that is a non-empty string, else `<agent folder>/sessions`, over `env`; the
    variable and `sessionDir` are read by the core's reader (`moxi.paths.pi_path`) as Pi
    reads them: a leading `~` under Pi's home, a `file://` URL as its path and, on
    Windows, a Git Bash or WSL drive path as the drive's. A folder the core's reader can't
    place is taken as given, so the listing finds nothing there, and `root_origin` says it
    can't be placed and what named it. With None, config `pi.root` when it is set, else
    the rule over this process's environment. A project's own Pi settings are not read.
    Raises `moxi.config.ConfigError` when the config file cannot be read."""
    if env is None:
        from .settings import configured

        found = configured("pi.root")
        if found is not None:
            return found
        env = os.environ
    return _pi_found(env).path


def pi_session_dir(work_dir: str, env: Mapping[str, str] | None = None) -> Path:
    """The folder Pi itself looks in for the id `pi --session` is given when it runs in
    `work_dir`: the session folder `PI_CODING_AGENT_SESSION_DIR` or Pi's own `sessionDir`
    setting names, else `<agent folder>/sessions/--<work_dir>--`, placed as `pi_root`
    places them, over `env` (this process's environment with None). Sessions' own
    `pi.root` is not read: Pi doesn't look there. Never raises."""
    found = _pi_found(os.environ if env is None else env)
    return found.path if found.is_session_dir else found.path / pi.cwd_dir_name(work_dir)


def root(harness: str, env: Mapping[str, str] | None = None) -> Path:
    """The harness's root (see `claude.projects_root`, `codex_root`, `opencode_root`,
    `pi_root`, `copilot_root`)."""
    if harness == CHAT:
        return upload_root(CHAT, env)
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
    if harness == COPILOT:
        return copilot_root(env)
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
    path = root(harness)
    if harness == CHAT:
        return RootOrigin(harness, path, UPLOADED, "the upload store")
    key = ROOT_KEYS[harness]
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
        if os.environ.get("MUSE_SESSIONS_DIR"):
            return RootOrigin(harness, path, "environment", "MUSE_SESSIONS_DIR")
        if os.environ.get("XDG_DATA_HOME"):
            return RootOrigin(harness, path, "environment",
                              "XDG_DATA_HOME/muse/sessions")
        return RootOrigin(harness, path, "default", "~/.local/share/muse/sessions")
    if harness == ANTIGRAVITY:
        return RootOrigin(harness, path, "default", "~/.gemini/antigravity-cli")
    if harness == PI:
        return _pi_origin(path)
    if harness == COPILOT:
        if os.environ.get("COPILOT_HOME"):
            return RootOrigin(harness, path, "environment", "COPILOT_HOME/session-state")
        default = "%USERPROFILE%/.copilot/session-state" if sys.platform == "win32" \
            else "~/.copilot/session-state"
        return RootOrigin(harness, path, "default", f"{default} (COPILOT_HOME is unset)")
    if os.environ.get("XDG_DATA_HOME"):
        return RootOrigin(harness, path, "environment",
                          "XDG_DATA_HOME/opencode/opencode.db")
    return RootOrigin(harness, path, "default",
                      "~/.local/share/opencode/opencode.db (XDG_DATA_HOME is unset)")


def _pi_origin(path: Path) -> RootOrigin:
    """Where Pi's root came from when sessions' config doesn't name it, in `pi_root`'s
    order. Pi's own `sessionDir` setting is Pi's default rule, so its source is
    `default`. A folder the core's reader can't place is said to be one, with what
    named it."""
    found = _pi_found(os.environ)
    if found.named_by == "PI_CODING_AGENT_SESSION_DIR":
        source, detail = "environment", found.named_by
    elif found.is_session_dir:
        source, detail = "default", found.named_by
    elif found.named_by:
        source, detail = "environment", f"{found.named_by}/sessions"
    else:
        default = "%USERPROFILE%/.pi/agent/sessions" if sys.platform == "win32" \
            else "~/.pi/agent/sessions"
        source, detail = "default", f"{default} ({PI_HOME_ENV} is unset)"
    if found.unplaced is not None:
        what = found.named_by or "the default agent folder"
        detail += (f"; Pi's folder can't be placed ({found.unplaced}), so {what} is read "
                   "as given")
    return RootOrigin(PI, path, source, detail)


#: Each root kind (`held_in`): where sessions holds a harness's sessions.
LIVE = "live"
COWORK = "cowork"
CLOUD = "cloud"
UPLOADED = "uploaded"
ARCHIVE = "archive"
CUT = "cut"
HELD_IN = (LIVE, COWORK, CLOUD, UPLOADED, ARCHIVE, CUT)


@dataclass(frozen=True)
class HarnessRoot:
    """One root sessions reads a harness's sessions from, and its kind (`held_in`). A
    root of kind `cut` is a folder a cut list's entries were listed under; `cut_from` is
    the kind that folder had when the list was cut, else None."""

    path: Path
    held_in: str
    cut_from: str | None = None

    def as_dict(self) -> dict[str, str]:
        out = {"root": str(self.path), "held_in": self.held_in}
        if self.cut_from is not None:
            out["cut_from"] = self.cut_from
        return out


def _norm_path(path: str | os.PathLike) -> str:
    return os.path.normpath(os.fspath(path))


#: The upload store's folder under sessions' data dir, and where each harness's sessions
#: sit in it: a Claude Code projects root, a Codex sessions root, an OpenCode database.
UPLOADS_DIR = "uploads"
UPLOAD_PARTS = {CHAT: ("chat",), CLAUDE: ("claude",), CODEX: ("codex",), OPENCODE: ("opencode", "opencode.db")}


def uploads_dir(env: Mapping[str, str] | None = None) -> Path:
    """The upload store: `<sessions data dir>/uploads`, over `env` (this process's
    environment when None)."""
    from moxi.paths import Layout

    return Layout("sessions").data_dir(env) / UPLOADS_DIR


def upload_root(harness: str, env: Mapping[str, str] | None = None) -> Path:
    """The upload store's root for `harness`: its `claude` folder (laid out as a projects
    root), its `codex` folder (laid out as a sessions root) or its OpenCode database."""
    return uploads_dir(env).joinpath(*UPLOAD_PARTS[harness])


def _same_archive_text(one: str | os.PathLike, two: str | os.PathLike) -> bool:
    """Whether two root spellings name the same place by the archive text rule."""
    return moxi_archives.archive_below(os.fspath(one), os.fspath(two)) == ()


def _default_env(harness: str, env: Mapping[str, str]) -> dict[str, str] | None:
    """`env` without the home variable of `harness`, when the harness's default folder is
    one sessions reads beside the folder that variable names: for Claude Code and Codex,
    while the variable is set and not empty and no root setting (`claude.projects`,
    `codex.sessions`) names the root. None otherwise. Raises `moxi.config.ConfigError`
    when the config file cannot be read."""
    if harness not in (CLAUDE, CODEX):
        return None
    variable = harness_table.built_in()[harness].own_dir_env
    if not env.get(variable) or _configured(harness) is not None:
        return None
    return {name: value for name, value in env.items() if name != variable}


def _default_root(harness: str, env: Mapping[str, str]) -> Path | None:
    """The root `harness` uses with its home variable unset, when sessions reads it beside
    the one that variable names (`_default_env`), whether or not it exists; None otherwise,
    and when no home places it. Raises `moxi.config.ConfigError` as `_default_env` does."""
    default_env = _default_env(harness, env)
    if default_env is None:
        return None
    try:
        return root(harness, default_env)
    except LookupError:
        return None


def _roots_of(harness: str, env: Mapping[str, str] | None = None, *,
              existing_only: bool = True,
              include_archives: bool = True,
              with_cut: bool = True) -> tuple[HarnessRoot, ...]:
    """The harness's own roots, in shadowing order: the reading process's, each configured
    account's, then the root the harness uses with its home variable unset
    (`_default_root`) when it exists, all live. Archive folders are included unless
    `include_archives` is false. With `with_cut`, each folder of the configured cut list
    (`configured_cut`) that is none of them follows as kind `cut`, so a guard covers
    both. A cut list that can't be read adds no folder here. With `existing_only` false,
    each Cowork root, each of sessions' own stores and the default root is given whether
    or not it exists."""
    from . import archives, cloud, cowork

    if harness not in HARNESSES:
        raise ValueError(f"{harness!r} is not a harness sessions reads")
    if harness == CHAT:
        store = upload_root(CHAT, env)
        return (HarnessRoot(store, UPLOADED),) if not existing_only or store.exists() else ()
    roots_env = dict(os.environ if env is None else env)
    ordered: list[HarnessRoot] = [HarnessRoot(root(harness, env), LIVE)]
    seen: set[str] = {moxi_accounts.path_key(ordered[0].path, roots_env)}
    root_texts = [str(ordered[0].path)]

    def add(path: Path, held_in: str) -> None:
        key = moxi_accounts.path_key(path, roots_env)
        if key not in seen:
            seen.add(key)
            root_texts.append(str(path))
            ordered.append(HarnessRoot(path, held_in))

    try:
        listed_accounts = moxi_accounts.listed(harness, roots_env)
    except ConfigError:
        listed_accounts = []
    for account in listed_accounts:
        if not account.configured:
            continue
        account_env = dict(roots_env)
        for name, value in moxi_accounts.env_for(account).items():
            if value is None:
                account_env.pop(name, None)
            else:
                account_env[name] = value
        add(root(harness, account_env), LIVE)
    default_root = _default_root(harness, roots_env)
    if default_root is not None and (not existing_only or default_root.is_dir()):
        add(default_root, LIVE)
    if harness == CLAUDE:
        cowork_roots = (cowork.cowork_dirs(env) if existing_only
                        else cowork.cowork_candidate_dirs(env))
        for cowork_root in cowork_roots:
            add(cowork_root, COWORK)
        store_root = cloud.store_root(env)
        if not existing_only or store_root.is_dir():
            add(store_root, CLOUD)
    if harness in UPLOAD_PARTS:
        store = upload_root(harness, env)
        if not existing_only or os.path.exists(store):
            add(store, UPLOADED)
    archive_texts: list[str] = []
    for archive_dir in archives.archive_dirs(harness) if include_archives else ():
        archive_text = os.fspath(archive_dir)
        if any(_same_archive_text(archive_text, known)
               for known in (*root_texts, *seen, *archive_texts)):
            continue
        archive_texts.append(archive_text)
        ordered.append(HarnessRoot(Path(archive_text), ARCHIVE))
    if with_cut:
        try:
            cut = configured_cut()
        except ConfigError:
            cut = None                   # the roots above are still the harness's
        for item in (cut.roots(harness) if cut is not None else ()):
            item_text = os.fspath(item.path)
            if item.cut_from == ARCHIVE:
                if any(_same_archive_text(item_text, known)
                       for known in (*root_texts, *seen, *archive_texts)):
                    continue
                archive_texts.append(item_text)
                ordered.append(item)
                continue
            key = moxi_accounts.path_key(item.path, roots_env)
            if key not in seen:
                seen.add(key)
                root_texts.append(item_text)
                ordered.append(item)
    return tuple(ordered)


def roots(harness: str, env: Mapping[str, str] | None = None) -> tuple[HarnessRoot, ...]:
    """Every root sessions reads `harness` from, in shadowing order, testing nothing:

    * every harness: the reading process's live root, then each configured account in the
      core `accounts` list, deduplicated by the core account path rule;
    * `claude` and `codex`: the default folder's root (`~/.claude/projects`,
      `~/.codex/sessions`) when it exists, live, while `CLAUDE_CONFIG_DIR` or `CODEX_HOME`
      names another folder and no root setting (`claude.projects`, `codex.sessions`) names
      the root, so a default folder in use is live whether or not the variable is set;
    * `claude`: each existing Cowork root when `cowork.enabled` is true, then the store of
      pulled cloud sessions (`cloud.store_root()`) when it exists;
    * `claude`, `codex` and `opencode` (`UPLOAD_PARTS`): the upload store's root for the
      harness, once an upload made it;
    * every harness: each archive folder.

    Chat has only its upload root, once an upload made it.

    While sessions' config names a cut list, the folders its entries for `harness` were
    listed under instead, each of kind `cut`, in the list's order; none for a harness the
    list leaves out.

    Raises `ValueError` for an unknown harness, and `moxi.config.ConfigError` when
    sessions' config, or the cut list it names, cannot be read. A refused core `accounts`
    setting does not raise: it reads as the implicit accounts only, so the process,
    Cowork and archive roots still stand.
    """
    if harness not in HARNESSES:
        raise ValueError(f"{harness!r} is not a harness sessions reads")
    cut = configured_cut()
    if cut is not None:
        return cut.roots(harness)
    return _roots_of(harness, env, existing_only=True, with_cut=False)


def root_kind(harness: str, path: str | os.PathLike,
              env: Mapping[str, str] | None = None) -> str:
    """The `held_in` kind of `path` for `harness`: the matching entry's kind when `path`
    is one of `roots(harness)`, by its text or as the real path of a root that is not an
    archive folder (nor a cut list's folder listed as one), else `live` (a plain harness
    root). `path` itself is compared by its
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
        if ARCHIVE in (item.held_in, item.cut_from):
            continue
        try:
            if os.path.realpath(item.path) == wanted:
                return item.held_in
        except OSError:
            continue
    return LIVE


# --- the cut list ---------------------------------------------------------------------------

#: How an entry that no longer checks out is refused.
CHANGED_SINCE = "changed since it was listed"
#: A `CutCheck`'s kind for an entry whose archive folder doesn't answer; the other kinds
#: are `cutlist.CHANGED` and `cutlist.GONE`.
OFFLINE = "offline"
#: Why a file that isn't there no longer checks out.
_GONE_FILE = "the file is gone"


def _cut_key(path: str | os.PathLike) -> str:
    """A path as a cut list's entries are looked up by: normalized by its text, and on
    Windows without regard to case."""
    return os.path.normcase(os.path.normpath(os.fspath(path)))


class ConfiguredCut:
    """The cut list sessions' config names, as read (`configured_cut`).

    * `path`: the list's file; `at`: the moment it was cut for (epoch seconds);
      `harnesses` and `left_out`: the harnesses it holds and leaves out; `entries`: its
      entries in file order.
    * `roots(harness)`: the folders its entries for `harness` were listed under, each of
      kind `cut`, in the list's order.
    * `listed(harness, root)`: the entries of transcripts (main and subagent files)
      listed under `root`, in the list's order.
    * `entry_for(source)`: the entry whose file, or archive copy, is `source`'s path.
    """

    def __init__(self, path: Path, cut_list: Any):
        from .cutlist import TOOL_RESULT

        self.path = path
        self.at = cut_list.at
        self.harnesses = cut_list.harnesses
        self.left_out = cut_list.left_out
        self.entries = cut_list.entries
        self._roots: dict[str, dict[str, HarnessRoot]] = {}
        self._listed: dict[tuple[str, str], list] = {}
        self._by_path: dict[str, list] = {}
        for entry in self.entries:
            key = _cut_key(entry.root)
            self._roots.setdefault(entry.harness, {}).setdefault(
                key, HarnessRoot(Path(entry.root), CUT, cut_from=entry.held_in))
            if entry.role != TOOL_RESULT:
                self._listed.setdefault((entry.harness, key), []).append(entry)
            for named in (entry.path, entry.archive):
                if named is not None:
                    self._by_path.setdefault(_cut_key(named), []).append(entry)

    def roots(self, harness: str) -> tuple[HarnessRoot, ...]:
        return tuple(self._roots.get(harness, {}).values())

    def root_of(self, harness: str, root: str | os.PathLike) -> HarnessRoot | None:
        """The cut root `root` names for `harness`, by its text, or None."""
        return self._roots.get(harness, {}).get(_cut_key(root))

    def listed(self, harness: str, root: str | os.PathLike) -> tuple:
        return tuple(self._listed.get((harness, _cut_key(root)), ()))

    def entry_for(self, source: Source) -> Any:
        """The entry for `source`'s file and agent (the first at its path when none
        names the agent), or None when the list holds none for that harness."""
        found = [entry for entry in self._by_path.get(_cut_key(source.path), ())
                 if entry.harness == source.harness]
        for entry in found:
            if entry.agent == source.agent_id:
                return entry
        return found[0] if found else None

    def not_held(self, what: str) -> str:
        """Why something the list doesn't hold is not read, in words."""
        return (f"{what} is not among the sessions shown here: past sessions are read only "
                f"from those listed in {self.path}")


_cut_lock = threading.Lock()
_cut_kept: dict[str, tuple[tuple[int, ...], ConfiguredCut]] = {}
_checked: dict[tuple[Any, str], tuple[int, ...]] = {}


def _signature(st: os.stat_result) -> tuple[int, ...]:
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)


def configured_cut() -> ConfiguredCut | None:
    """The cut list sessions' config names (`cut_list`), or None when it names none. Read
    again only when its file changes. Raises `moxi.config.ConfigError` when sessions'
    config, or the list it names, can't be read: a reader then reads nothing rather than
    the live roots."""
    from .cutlist import BadCutList, load
    from .settings import current

    settings = current()
    named = settings["cut_list"]
    if named is None:
        return None
    path = Path(named)
    fix = "point cut_list at a cut list make_cut_list wrote, or set it empty"
    try:
        signature = _signature(os.stat(path))
        with _cut_lock:
            kept = _cut_kept.get(str(path))
        if kept is not None and kept[0] == signature:
            return kept[1]
        made = ConfiguredCut(path, load(path))
    except OSError as exc:
        raise ConfigError(settings.file, "cut_list",
                          f"{path} can't be read: {exc.strerror or exc}", fix) from None
    except BadCutList as exc:
        raise ConfigError(settings.file, "cut_list", f"not a cut list: {exc}", fix) from None
    with _cut_lock:
        _cut_kept.clear()
        _cut_kept[str(path)] = (signature, made)
    return made


@dataclass(frozen=True)
class CutCheck:
    """How one cut-list entry checks out: the `path` to read it from (its live file or
    its archive copy) and that file's `stat`, or `reason`, why it is refused, and its
    `kind`: `cutlist.CHANGED` (a file is there and differs, or can't be read),
    `cutlist.GONE` (no file is there) or `OFFLINE` (its archive folder doesn't answer)."""

    path: str | None = None
    stat: os.stat_result | None = None
    reason: str | None = None
    kind: str | None = None


def _check_file(entry: Any, path: str) -> tuple[os.stat_result | None, str | None]:
    """`path`'s stat when it holds `entry` up to its byte as the list saw it, else why
    not. A file whose stat is the one it last checked out at is not read again."""
    from .cutlist import tail_sha256

    try:
        st = os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        return None, _GONE_FILE
    except OSError as exc:
        return None, f"the file can't be read ({exc.strerror or exc})"
    signature = _signature(st)
    with _cut_lock:
        if _checked.get((entry, path)) == signature:
            return st, None
    if st.st_size < entry.byte:
        return None, "the file is shorter than its cut"
    try:
        said = tail_sha256(path, entry.byte)
    except ValueError:
        return None, "the file is shorter than its cut"
    except OSError as exc:
        return None, f"the file can't be read ({exc.strerror or exc})"
    if said != entry.tail_sha256:
        return None, "the file's bytes before its cut differ"
    with _cut_lock:
        _checked[(entry, path)] = signature
    return st, None


def _archive_dir_of(entry: Any, path: str) -> str:
    """The archive folder an entry's file in one lies in: its root for an entry listed
    under an archive folder, else its archive copy's path less `rel_path`."""
    if path == entry.path:
        return entry.root
    return str(Path(path).parents[len(entry.rel_path.split("/")) - 1])


def check_cut(entries: Iterable[Any]) -> dict[Any, CutCheck]:
    """How each entry checks out: its live file when that holds it up to its byte as the
    list saw it (the SHA-256 of the bytes before the byte), else its archive copy. An
    entry listed under an archive folder is read there. Before any file in an archive
    folder is opened, every archive folder the entries need is tested together, one wait
    of at most `archives.answer_wait_s`: one that doesn't answer, or answers empty, is
    not opened, and its entries are refused as offline. An entry whose file is gone or
    differs from both is refused as changed since it was listed. Never raises for what a
    file holds; raises `moxi.config.ConfigError` when sessions' config can't be read."""
    from .archives import archive_answers
    from .cutlist import CHANGED, GONE

    out: dict[Any, CutCheck] = {}
    why: dict[Any, str] = {}
    waiting: list[tuple[Any, str, str]] = []
    for entry in dict.fromkeys(entries):
        if entry.held_in == ARCHIVE:
            waiting.append((entry, entry.path, _archive_dir_of(entry, entry.path)))
            continue
        st, why[entry] = _check_file(entry, entry.path)
        if st is not None:
            out[entry] = CutCheck(entry.path, st)
        elif entry.archive is not None:
            waiting.append((entry, entry.archive, _archive_dir_of(entry, entry.archive)))
        else:
            out[entry] = CutCheck(reason=f"{CHANGED_SINCE}: {why[entry]}",
                                  kind=GONE if why[entry] == _GONE_FILE else CHANGED)
    if waiting:
        said = archive_answers([archive_dir for _, _, archive_dir in waiting])
        for entry, path, archive_dir in waiting:
            answer = said[archive_dir]
            first = f"{why[entry]}, and " if entry in why else ""
            if not answer.ok or answer.empty:
                how = answer.reason if not answer.ok else "it answered empty (unmounted?)"
                out[entry] = CutCheck(reason=(
                    f"{first}the archive folder {archive_dir} it is read from is offline: {how}"),
                    kind=OFFLINE)
                continue
            st, last = _check_file(entry, path)
            if st is not None:
                out[entry] = CutCheck(path, st)
            else:
                copy = "its archive copy" if entry in why else "the file"
                gone = last == _GONE_FILE and why.get(entry, _GONE_FILE) == _GONE_FILE
                out[entry] = CutCheck(reason=(
                    f"{CHANGED_SINCE}: {first}{last.replace('the file', copy, 1)}"),
                    kind=GONE if gone else CHANGED)
    return out


__all__ = [
    "ARCHIVE",
    "CHANGED_SINCE",
    "CLOUD",
    "COWORK",
    "CUT",
    "ConfiguredCut",
    "CutCheck",
    "FILE_HEADERS",
    "HEAD_BYTES",
    "HEAD_LINES",
    "HELD_IN",
    "HarnessRoot",
    "Header",
    "LIVE",
    "OFFLINE",
    "ROOT_KEYS",
    "RootOrigin",
    "Source",
    "UPLOADED",
    "UPLOADS_DIR",
    "antigravity_root",
    "check_cut",
    "claude_head_name",
    "claude_header",
    "claude_named_head",
    "codex_head",
    "codex_header",
    "codex_root",
    "configured_cut",
    "copilot_header",
    "copilot_root",
    "file_header",
    "grok_header",
    "grok_root",
    "muse_header",
    "muse_root",
    "opencode_header",
    "opencode_root",
    "pi_header",
    "pi_root",
    "pi_session_dir",
    "plain_unpack",
    "root",
    "root_kind",
    "root_origin",
    "roots",
    "sidecar_labels",
    "simple_header",
    "unpack",
    "upload_root",
    "uploads_dir",
]
