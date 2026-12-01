"""Claude Desktop's local Cowork sessions: where Desktop keeps them, how the walk finds
them, and how an `audit.jsonl` stream-json log maps into sessions' shape.

**Where Desktop keeps them (`desktop_dirs`, `cowork_dirs`).** Each Desktop data folder holds
a `local-agent-mode-sessions` directory, which is one Cowork root:

* Linux: `${XDG_CONFIG_HOME:-~/.config}/Claude`, `${XDG_CONFIG_HOME:-~/.config}/Claude-3p`
* macOS: `~/Library/Application Support/Claude`, `~/Library/Application Support/Claude-3p`
* Windows: `%APPDATA%\\Claude`, each `%LOCALAPPDATA%\\Packages\\Claude_*\\LocalCache\\Roaming\\Claude`
  (the Store build, matched by its `Claude_` prefix), `%LOCALAPPDATA%\\Claude-3p`

Config `cowork.desktop_dirs` replaces the table when non-empty. Config `cowork.enabled`
(false by default) switches Cowork roots on; while it is off, no Desktop folder is looked at.

**What is read.** Under a Cowork root, each session lives in a directory named `local_*`
(`LOCAL_SESSION_DIR`: `local_<id>` or `local_ditto_<id>`) at most `MAX_DEPTH` (5) levels
below the root. The walk lists directory names only and never descends into a `local_*`
folder except into `.claude/projects` (read as a Claude Code projects root) and to inspect
`audit.jsonl`. It never opens `local_<id>.json` metadata, `.audit-key`, `uploads` or
`outputs`, and never writes, locks or changes modes anywhere in a Desktop folder.

**The audit log (`audit.jsonl`).** Read when a session has no Claude Code transcript in the
Cowork root. Its session id is the `session_id` of its first `system/init` line within
`AUDIT_HEAD_BYTES` (1 MiB); every line of the file reads as that one session, even though
person prompt lines carry Desktop's own id. A line with a `parent_tool_use_id` belongs to
the subagent that tool call started, keyed by that tool use id; the main read takes only
lines with none.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

from moxi import paths as moxi_paths

from . import claude
from .shape import (BAD_STRUCTURE, CLAUDE, UNKNOWN, Hook, Malformed, Message, Record,
                    Request, ToolCall, ToolResult, tool_summary)
from .source import Header, Source
from .writer import opening

#: The subdirectory inside each Claude Desktop data folder that holds Cowork sessions.
COWORK_SESSIONS_DIR = "local-agent-mode-sessions"
#: A Cowork session directory's name (`local_<id>`, `local_ditto_<id>`); excludes files
#: such as `local_<id>.json`.
LOCAL_SESSION_DIR = re.compile(r"^local_[A-Za-z0-9_-]+$")
#: How many levels below a Cowork root the walk looks for `local_*` session directories.
MAX_DEPTH = 5
#: The stream-json log file inside a Cowork session directory.
AUDIT_NAME = "audit.jsonl"
#: How far into an audit log sessions reads looking for its first `system/init` line.
AUDIT_HEAD_BYTES = 1024 * 1024

#: Audit log line types that produce no record.
AUDIT_IGNORED_TYPES = frozenset({"rate_limit_event", "result", "tool_use_summary"})
#: Audit log `system` subtypes that produce no record (`init` feeds the header only).
AUDIT_IGNORED_SYSTEM = frozenset({
    "init", "status", "api_retry", "permission_request", "permission_response",
})
#: Top-level keys mapped on audit lines (kept out of `extra`, while `uuid` stays in `extra`).
_AUDIT_NAMED = frozenset({
    "type", "timestamp", "_audit_timestamp", "_audit_hmac", "session_id", "sessionId",
    "parent_tool_use_id", "message", "subtype", "isReplay", "isSynthetic",
})


# --- per-system Desktop folders -----------------------------------------------------------

def _expand_in(value: str, env: Mapping[str, str]) -> Path:
    """Expand a leading `~` using `env` alone (never this process's own HOME)."""
    if value == "~" or value.startswith(("~/", "~\\")):
        try:
            home_dir = str(moxi_paths.home(env))
        except LookupError:
            home_dir = os.path.expanduser("~")
        return Path(home_dir + value[1:])
    return Path(os.path.expanduser(value))


def _windows_app_dirs(env: Mapping[str, str]) -> tuple[str | None, str | None]:
    """Roaming (`APPDATA`) and local (`LOCALAPPDATA`) application data directories from
    `env` (or Windows shell known folders when running on Windows and unset)."""
    roaming = (env.get("WIN_PD_OVERRIDE_APPDATA") or "").strip() or env.get("APPDATA") or None
    local = (env.get("WIN_PD_OVERRIDE_LOCAL_APPDATA") or "").strip() or env.get("LOCALAPPDATA") or None
    if sys.platform == "win32" and (roaming is None or local is None):
        try:
            shell_roaming, shell_local = moxi_paths._windows_dirs(env)
        except OSError:
            shell_roaming, shell_local = None, None
        roaming = roaming or shell_roaming
        local = local or shell_local
    return roaming, local


def _windows_store_dirs(local: str) -> list[Path]:
    """Each `%LOCALAPPDATA%\\Packages\\Claude_*\\LocalCache\\Roaming\\Claude` directory,
    matched by the `Claude_` prefix and sorted by package name."""
    packages_dir = Path(local) / "Packages"
    try:
        with os.scandir(packages_dir) as it:
            matched = []
            for entry in it:
                if not entry.name.startswith("Claude_"):
                    continue
                try:
                    if entry.is_dir():
                        matched.append(entry.name)
                except OSError:
                    continue
            matched.sort()
    except OSError:
        return []
    return [packages_dir / name / "LocalCache" / "Roaming" / "Claude" for name in matched]


def desktop_dirs(env: Mapping[str, str] | None = None, *,
                 system: str | None = None) -> tuple[Path, ...]:
    """Claude Desktop's data folders for `system` (`sys.platform` when None), built from
    `env` (`os.environ` when None) and the core's path helpers.

    Each returned folder's `local-agent-mode-sessions` is one Cowork root. The table is
    built without hard-coded home paths; on Windows the Store build's package folder is
    matched by its `Claude_` prefix under `%LOCALAPPDATA%\\Packages`.
    """
    effective_env = os.environ if env is None else env
    plat = sys.platform if system is None else system
    if plat == "win32":
        roaming, local = _windows_app_dirs(effective_env)
        out: list[Path] = []
        if roaming:
            out.append(Path(roaming) / "Claude")
        if local:
            out.extend(_windows_store_dirs(local))
            out.append(Path(local) / "Claude-3p")
        return tuple(dict.fromkeys(out))
    if plat == "darwin":
        given_home = effective_env.get("HOME")
        base = Path(given_home) if given_home else moxi_paths.home(effective_env)
        support = base / "Library" / "Application Support"
        return (support / "Claude", support / "Claude-3p")
    # Linux (and other POSIX)
    xdg = effective_env.get("XDG_CONFIG_HOME")
    if xdg:
        config_base = _expand_in(xdg, effective_env)
    else:
        given_home = effective_env.get("HOME")
        base = Path(given_home) if given_home else moxi_paths.home(effective_env)
        config_base = base / ".config"
    return (config_base / "Claude", config_base / "Claude-3p")


def candidate_desktop_dirs(env: Mapping[str, str] | None = None, *,
                           system: str | None = None) -> tuple[Path, ...]:
    """The Desktop data folders configured (`cowork.desktop_dirs`), or the per-system
    table (`desktop_dirs`) when empty. Returns none when `cowork.enabled` is false."""
    from .settings import current

    settings = current()
    if not settings["cowork.enabled"]:
        return ()
    effective_env = os.environ if env is None else env
    configured = settings["cowork.desktop_dirs"]
    if configured:
        out = [Path(os.path.normpath(os.fspath(_expand_in(item, effective_env))))
               for item in configured if isinstance(item, str) and item.strip()]
        return tuple(dict.fromkeys(out))
    return desktop_dirs(effective_env, system=system)


def cowork_candidate_dirs(env: Mapping[str, str] | None = None, *,
                          system: str | None = None) -> tuple[Path, ...]:
    """Every candidate Cowork root (`<desktop_dir>/local-agent-mode-sessions`) when
    `cowork.enabled` is true, without testing whether each folder exists; empty when
    `cowork.enabled` is false."""
    return tuple(desktop_dir / COWORK_SESSIONS_DIR
                 for desktop_dir in candidate_desktop_dirs(env, system=system))


def cowork_dirs(env: Mapping[str, str] | None = None, *,
                system: str | None = None) -> tuple[Path, ...]:
    """Each existing Cowork root (`<desktop_dir>/local-agent-mode-sessions`), in order,
    when `cowork.enabled` is true; empty when `cowork.enabled` is false. Raises
    `moxi.config.ConfigError` when sessions' config cannot be read."""
    return tuple(root_dir for root_dir in cowork_candidate_dirs(env, system=system)
                 if os.path.lexists(root_dir))


# --- identifying an audit source ----------------------------------------------------------

def is_audit_path(path: str | os.PathLike) -> bool:
    """Whether `path` is a Cowork session's `audit.jsonl` (`.../local_*/audit.jsonl`)."""
    p = Path(path)
    return p.name == AUDIT_NAME and LOCAL_SESSION_DIR.match(p.parent.name) is not None


def is_audit_source(source: Source) -> bool:
    """Whether `source` reads a Cowork `audit.jsonl` stream-json log."""
    return source.harness == CLAUDE and is_audit_path(source.path)


# --- walking a Cowork root ----------------------------------------------------------------

def iter_local_dirs(root: Path, entries_fn) -> Iterator[Path]:
    """Yield every `local_*` session directory up to `MAX_DEPTH` levels below `root`.

    Uses `entries_fn(target_dir, listed=...)` so unreadable directories are recorded on
    the caller's walk. Lists directory names only, opens no file, and never descends
    into a `local_*` directory.
    """
    def _walk(current_dir: Path, depth: int, *, listed: bool) -> Iterator[Path]:
        if depth >= MAX_DEPTH:
            return
        for entry in entries_fn(current_dir, listed=listed):
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if not is_dir:
                continue
            if LOCAL_SESSION_DIR.match(entry.name):
                yield Path(entry.path)
            else:
                yield from _walk(Path(entry.path), depth + 1, listed=True)

    yield from _walk(root, 0, listed=False)


# --- reading an audit log's head and subagent ids -----------------------------------------

def audit_session_id(path: str | os.PathLike, *,
                     max_bytes: int = AUDIT_HEAD_BYTES) -> tuple[str | None, str | None]:
    """The Claude session id (`session_id`) from an audit log's first `system/init` line
    within `max_bytes` (1 MiB). Returns `(session_id, None)` or `(None, reason)`."""
    try:
        with open(path, "rb") as fh:
            read_bytes = 0
            while read_bytes < max_bytes:
                line = fh.readline(max_bytes - read_bytes)
                if not line:
                    break
                read_bytes += len(line)
                if b'"init"' not in line:
                    continue
                entry = claude.parse_line(line)
                if (entry is not None and entry.get("type") == "system"
                        and entry.get("subtype") == "init"):
                    sid = entry.get("session_id")
                    if isinstance(sid, str) and claude.SAFE_ID_RE.match(sid):
                        return sid, None
    except OSError as exc:
        return None, exc.strerror or str(exc)
    return None, "no system/init line with a session_id in the first 1 MiB"


def _audit_timestamp(entry: dict) -> float | None:
    """A line's time: `timestamp` where it has one, else `_audit_timestamp`."""
    stamp = claude.parse_timestamp(entry.get("timestamp"))
    if stamp is not None:
        return stamp
    return claude.parse_timestamp(entry.get("_audit_timestamp"))


def audit_header(source: Source, handle: BinaryIO, end: int) -> Header:
    """An audit log's header: `cwd`, `version` (`claude_code_version`), `model` (in
    `extra`) and `session_id` from its first `system/init` line within `AUDIT_HEAD_BYTES`,
    and `started` from the first line with a timestamp."""
    handle.seek(0)
    limit = min(end, AUDIT_HEAD_BYTES)
    offset = 0
    found_init: dict[str, Any] | None = None
    started: float | None = None
    while offset < limit:
        raw = handle.readline(limit - offset)
        if not raw:
            break
        offset += len(raw)
        if started is not None and found_init is not None:
            break
        if found_init is None and b'"init"' not in raw and started is not None:
            continue
        entry = claude.parse_line(raw)
        if entry is None:
            continue
        if started is None:
            started = _audit_timestamp(entry)
        if (found_init is None and entry.get("type") == "system"
                and entry.get("subtype") == "init"):
            found_init = entry
            if started is not None:
                break
    cwd: Any = UNKNOWN
    version: Any = UNKNOWN
    init_sid: Any = UNKNOWN
    extra: dict[str, Any] = {}
    if found_init is not None:
        if isinstance(found_init.get("cwd"), str):
            cwd = found_init["cwd"]
        if isinstance(found_init.get("claude_code_version"), str):
            version = found_init["claude_code_version"]
        if isinstance(found_init.get("session_id"), str):
            init_sid = found_init["session_id"]
        if isinstance(found_init.get("model"), str):
            extra["model"] = found_init["model"]
    session_id = source.session_id if source.session_id is not None else init_sid
    subagent = source.agent_id is not None
    return Header(
        harness=CLAUDE,
        session_id=session_id,
        agent_id=source.agent_id,
        cwd=cwd,
        version=version,
        started=UNKNOWN if started is None else started,
        parent=session_id if subagent else None,
        entrypoint=UNKNOWN,
        labels=None,
        extra=extra,
    )


def audit_subagent_ids(path: str | os.PathLike, *,
                       end: int | None = None) -> tuple[str, ...]:
    """Every distinct non-empty `parent_tool_use_id` in an audit log, in order of first
    appearance. Raises `OSError` when the file cannot be read."""
    seen: dict[str, None] = {}
    with open(path, "rb") as fh:
        size = os.fstat(fh.fileno()).st_size
        stop = size if end is None else min(size, end)
        offset = 0
        while offset < stop:
            raw = fh.readline(stop - offset)
            if not raw:
                break
            offset += len(raw)
            if b'"parent_tool_use_id"' not in raw:
                continue
            entry = claude.parse_line(raw)
            if entry is None:
                continue
            parent_tu = entry.get("parent_tool_use_id")
            if isinstance(parent_tu, str) and parent_tu:
                seen.setdefault(parent_tu, None)
    return tuple(seen)


# --- mapping audit lines into records -----------------------------------------------------

def _belongs_to(entry: dict, agent_id: str | None) -> bool:
    """Whether `entry` belongs to the main session (`agent_id` None) or subagent
    `agent_id`."""
    parent_tu = entry.get("parent_tool_use_id")
    owner = parent_tu if isinstance(parent_tu, str) and parent_tu else None
    return owner == agent_id


def is_audit_turn_start(raw: bytes, *, agent_id: str | None = None) -> str | None:
    """The turn id (`uuid`) opened by an audit log line if it is a non-replay,
    non-synthetic user text message belonging to `agent_id`, else None."""
    if b'"user"' not in raw:
        return None
    entry = claude.parse_line(raw)
    if entry is None or entry.get("type") != "user":
        return None
    if not _belongs_to(entry, agent_id):
        return None
    if entry.get("isReplay") is True or entry.get("isSynthetic") is True:
        return None
    msg = entry.get("message")
    if not isinstance(msg, dict):
        return None
    content = msg.get("content")
    has_text = isinstance(content, str) or (
        isinstance(content, list)
        and any(isinstance(b, dict) and b.get("type") not in claude.TOOL_RESULT_BLOCKS
                for b in content)
    )
    if not has_text:
        return None
    uid = entry.get("uuid")
    return uid if isinstance(uid, str) and uid else None


def _audit_common(entry: dict, raw_kind: str, position: dict, session_id: Any,
                  agent_id: str | None, prompt_id: str | None, *, keep_raw: bool) -> dict:
    stamp = _audit_timestamp(entry)
    extra = {key: value for key, value in entry.items()
             if key not in _AUDIT_NAMED and value is not True and value is not False}
    return {
        "harness": CLAUDE,
        "session_id": session_id if session_id is not None else UNKNOWN,
        "agent_id": agent_id,
        "at": position,
        "time": UNKNOWN if stamp is None else stamp,
        "turn_id": prompt_id if prompt_id else UNKNOWN,
        "raw_kind": raw_kind,
        "extra": extra,
        "raw": entry if keep_raw else None,
    }


def _audit_content(entry: dict, message: dict, role: str, common: dict, *,
                   synthetic: bool) -> list[Record]:
    flags = {key: value for key, value in entry.items()
             if isinstance(value, bool) and key != "isSidechain"}
    out: list[Record] = []
    texts: list[str] = []
    kinds: list[str] = []
    slot: int | None = None
    content = message.get("content")
    if isinstance(content, str):
        texts.append(content)
        kinds.append("text")
        slot = 0
    elif isinstance(content, list):
        for block in content:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            btype = btype if isinstance(btype, str) else "?"
            if btype in claude.TOOL_CALL_BLOCKS:
                name = claude._said(block, "name")
                tool_input = block.get("input")
                out.append(ToolCall(**common, call_id=claude._said(block, "id"), name=name,
                                    input=tool_input, server=claude._server(name),
                                    summary=tool_summary(name, tool_input)))
            elif role == "user" and btype in claude.TOOL_RESULT_BLOCKS:
                output = claude._result_text(block.get("content"))
                is_error = block.get("is_error") is True
                out.append(ToolResult(**common, call_id=claude._said(block, "tool_use_id"),
                                      output=output, is_error=is_error,
                                      size_bytes=len(output.encode("utf-8", "replace"))))
                refused = claude.HOOK_ERROR.match(output) if is_error else None
                if refused is not None:
                    out.append(Hook(**common, event=refused.group(1),
                                    label=f"{refused.group(1)}:{refused.group(2)}",
                                    outcome="refused", text=output[refused.end():]))
            elif btype in claude.THINKING_BLOCKS:
                thought = block.get("thinking")
                out.append(Message(**common, role=role, reasoning=True,
                                   text=thought if isinstance(thought, str) else "",
                                   content_kinds=(btype,), flags=flags,
                                   origin=UNKNOWN, origin_kind=None,
                                   synthetic=synthetic,
                                   injected=synthetic))
            else:
                if slot is None:
                    slot = len(out)
                kinds.append(btype)
                if btype == "text" and isinstance(block.get("text"), str):
                    texts.append(block["text"])
    if slot is not None:
        text = "\n".join(texts)
        if role == "assistant":
            injected: Any = synthetic
        else:
            is_composed = (entry.get("isSynthetic") is True
                           or any(entry.get(f) is True for f in claude.COMPOSED_FLAGS)
                           or opening(text).startswith(claude.WRAPPER_TAGS)
                           or text.strip() in claude.INTERRUPT_LINES)
            injected = True if is_composed else False
        model = message.get("model") if role == "assistant" else None
        out.insert(slot, Message(**common, role=role, text=text,
                                 content_kinds=tuple(kinds), flags=flags,
                                 origin=UNKNOWN, origin_kind=None,
                                 model=model if isinstance(model, str) else UNKNOWN,
                                 synthetic=synthetic, injected=injected))
    return out


def audit_line_records(raw: bytes | str, *, position: dict, session_id: Any = None,
                       agent_id: str | None = None, prompt_id: str | None = None,
                       keep_raw: bool = False, unterminated: bool = False,
                       content: bool = True,
                       ) -> tuple[tuple | None, list[Record], str | None]:
    """Map one `audit.jsonl` line into `(pending_request, records, prompt_id)`.

    Lines belonging to another subagent (or to a subagent when `agent_id` is None) produce
    no records. `system/init`, `rate_limit_event`, `result/*`, `system/status`,
    `system/api_retry`, `system/permission_*`, `tool_use_summary`, and `user` lines marked
    `isReplay` produce no records.
    """
    entry, why = claude.decode(raw)
    if why is not None:
        if agent_id is not None:
            return None, [], prompt_id
        data = raw if isinstance(raw, bytes) else raw.encode("utf-8")
        return None, [Malformed(harness=CLAUDE, session_id=session_id or UNKNOWN,
                                agent_id=agent_id, at=position,
                                turn_id=prompt_id if prompt_id else UNKNOWN,
                                raw=data.strip(b"\r\n"),
                                unterminated=unterminated, why=why)], prompt_id
    if entry is None:
        return None, [], prompt_id

    kind = entry.get("type")
    kind = kind if isinstance(kind, str) else ""
    subtype = entry.get("subtype") if kind == "system" else None
    raw_kind = f"system/{subtype}" if isinstance(subtype, str) else kind

    if (kind in AUDIT_IGNORED_TYPES
            or (kind == "system" and (subtype in AUDIT_IGNORED_SYSTEM
                                      or (isinstance(subtype, str)
                                          and subtype.startswith("permission_"))))):
        return None, [], prompt_id

    if not _belongs_to(entry, agent_id):
        return None, [], prompt_id

    if kind == "user":
        if entry.get("isReplay") is True:
            return None, [], prompt_id
        message = entry.get("message")
        if not isinstance(message, dict):
            data = raw if isinstance(raw, bytes) else raw.encode("utf-8")
            common = _audit_common(entry, raw_kind, position, session_id, agent_id,
                                   prompt_id, keep_raw=keep_raw)
            return None, [Malformed(**{**common, "raw": data.strip(b"\r\n")},
                                    unterminated=unterminated, why=BAD_STRUCTURE)], prompt_id
        msg_content = message.get("content")
        has_text = isinstance(msg_content, str) or (
            isinstance(msg_content, list)
            and any(isinstance(b, dict) and b.get("type") not in claude.TOOL_RESULT_BLOCKS
                    for b in msg_content)
        )
        if has_text and entry.get("isSynthetic") is not True:
            uid = entry.get("uuid")
            if isinstance(uid, str) and uid:
                prompt_id = uid
        if not content:
            return None, [], prompt_id
        common = _audit_common(entry, raw_kind, position, session_id, agent_id,
                               prompt_id, keep_raw=keep_raw)
        return None, _audit_content(entry, message, "user", common, synthetic=False), prompt_id

    if kind == "assistant":
        message = entry.get("message")
        if not isinstance(message, dict):
            data = raw if isinstance(raw, bytes) else raw.encode("utf-8")
            common = _audit_common(entry, raw_kind, position, session_id, agent_id,
                                   prompt_id, keep_raw=keep_raw)
            return None, [Malformed(**{**common, "raw": data.strip(b"\r\n")},
                                    unterminated=unterminated, why=BAD_STRUCTURE)], prompt_id
        common = _audit_common(entry, raw_kind, position, session_id, agent_id,
                               prompt_id, keep_raw=keep_raw)
        synthetic = message.get("model") == claude.SYNTHETIC_MODEL
        usage = message.get("usage")
        pending = None
        if isinstance(usage, dict):
            key = claude.request_key(entry, position.get("line"))
            pending = (entry, message, usage, common, key)
        if not content:
            return pending, [], prompt_id
        recs = _audit_content(entry, message, "assistant", common, synthetic=synthetic)
        return pending, recs, prompt_id

    return None, [], prompt_id


class AuditMapper:
    """Forward mapper for a Cowork `audit.jsonl` log, matching `claude.Mapper`'s interface."""

    def __init__(self, *, session_id: str | None = None, agent_id: str | None = None,
                 keep_raw: bool = False, prompt_id: str | None = None,
                 open_key: str | None = None,
                 kinds: frozenset[str] | set[str] | None = None):
        self.session_id = session_id
        self.agent_id = agent_id
        self.keep_raw = keep_raw
        self.prompt_id = prompt_id
        self.open_key = open_key
        self.closed: list[str] = []
        self.started: list[str] = []
        self._held: tuple | None = None
        self.kinds = frozenset(kinds) if kinds is not None else None
        self._content = self.kinds is None or not self.kinds.isdisjoint(claude.CONTENT_KINDS)

    def _end_open(self, out: list[Record], key: str | None) -> None:
        held = self._held
        if held is not None and held[4] != key:
            out.append(claude._build(held, final=True))
            self._held = None
        if self.open_key is not None and self.open_key != key:
            self.closed.append(self.open_key)
            self.open_key = None

    def _turn(self, prompt_id: str | None) -> None:
        if prompt_id is not None and prompt_id != self.prompt_id:
            self.started.append(prompt_id)
        self.prompt_id = prompt_id

    def skip(self, raw: bytes) -> bool:
        """Pass by audit lines that cannot produce a kept record or change state."""
        if self.kinds is None or "malformed" in self.kinds:
            return False
        if b"\\u" in raw or b"\x00" in raw:
            return False
        return b'"user"' not in raw and b'"assistant"' not in raw

    def feed(self, raw: bytes | str, *, line: int, offset: int,
             unterminated: bool = False) -> list[Record]:
        pending, recs, prompt_id = audit_line_records(
            raw, position={"line": line, "offset": offset},
            session_id=self.session_id, agent_id=self.agent_id,
            prompt_id=self.prompt_id, keep_raw=self.keep_raw,
            unterminated=unterminated, content=self._content)
        self._turn(prompt_id)
        out: list[Record] = []
        if pending is not None:
            key = pending[4]
            self._end_open(out, key)
            if self.open_key == key:
                self.open_key = None
            self._held = pending
        out.extend(recs)
        return out

    def finish(self) -> list[Record]:
        held, self._held = self._held, None
        if held is None:
            return []
        self.open_key = held[4]
        return [claude._build(held, final=False)]


def audit_build_request(pending: tuple, *, final: bool) -> Request:
    """Build a `Request` from a pending tuple produced by `audit_line_records`."""
    return claude._build(pending, final=final)


@dataclass(frozen=True)
class CoworkRootSummary:
    """What one Cowork root holds: whether it listed, how many sessions read from
    transcripts vs audit logs, and how many unreadable parts (audit logs with no
    `system/init` included) were met."""

    root: Path
    ok: bool
    reason: str | None = None
    transcripts: int = 0
    audit_logs: int = 0
    unreadable: int = 0

    @property
    def sessions(self) -> int:
        return self.transcripts + self.audit_logs

    def describe(self) -> str:
        if not self.ok:
            return f"{self.root} (unreadable: {self.reason})"
        total = self.sessions
        word = "session" if total == 1 else "sessions"
        parts = [f"{self.transcripts} from transcript", f"{self.audit_logs} from audit log"]
        if self.unreadable:
            parts.append(f"{self.unreadable} unreadable")
        return f"{self.root} ({total} {word}: {', '.join(parts)})"


def summarize_root(root_dir: Path) -> CoworkRootSummary:
    """List one Cowork root (without reading full heads) and count its transcript and
    audit-log sessions and unreadable entries."""
    from . import find

    listing = find.sources(CLAUDE, root=root_dir, heads=False)
    if not listing.ok:
        return CoworkRootSummary(root=root_dir, ok=False, reason=listing.reason)
    mains = [entry for entry in listing if entry.kind == "main"]
    audit_count = sum(1 for entry in mains if is_audit_source(entry.source))
    return CoworkRootSummary(
        root=root_dir,
        ok=True,
        transcripts=len(mains) - audit_count,
        audit_logs=audit_count,
        unreadable=len(listing.unreadable),
    )


__all__ = [
    "COWORK_SESSIONS_DIR", "LOCAL_SESSION_DIR", "MAX_DEPTH", "AUDIT_NAME",
    "AUDIT_HEAD_BYTES", "AUDIT_IGNORED_TYPES", "AUDIT_IGNORED_SYSTEM",
    "CoworkRootSummary", "summarize_root",
    "desktop_dirs", "candidate_desktop_dirs", "cowork_candidate_dirs", "cowork_dirs",
    "is_audit_path", "is_audit_source", "iter_local_dirs", "audit_session_id",
    "audit_header", "audit_subagent_ids", "is_audit_turn_start",
    "audit_line_records", "AuditMapper", "audit_build_request",
]
