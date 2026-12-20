"""sessions' config, read through `moxi.config` at each use.

Three keys name a root read when the caller hands none in: `claude.projects` (Claude
Code's projects root), `codex.sessions` (Codex's sessions root) and `opencode.database`
(OpenCode's database). Unset, each is the harness's own default in the reading process's
environment. `claude.account_dirs` names every Claude Code account folder on the machine;
the reading process's own account comes first and duplicates are dropped.
`guard.transcript_read` is the transcript-read guard's switch
(`moxi_sessions.readguard`), off by default, and `guard.transcript_read_escapes` names the
`moxi` verbs that guard lets through (`["sessions"]` by default). `list.recent_s` is how
many seconds after its last change a session counts as active recently in a list (3600 by
default). `cowork.enabled` (false by default) switches Claude Desktop's local Cowork roots
on, and `cowork.desktop_dirs` replaces the per-system Desktop data folders when non-empty.
`uploads.max_file_mib` (2048) is the largest file an upload takes, a zip counted packed,
and `uploads.max_read_mib` (8192) the most one upload reads (`moxi_sessions.uploads`).
`cut_list` names a cut list (`moxi_sessions.cutlist`), empty by default.
"""

from __future__ import annotations

from pathlib import Path

from moxi.config import Schema, Settings, load

MODULE = "sessions"
SCHEMA_RESOURCE = "settings.toml"

_schema: Schema | None = None


def schema() -> Schema:
    """The module's schema, parsed once per process."""
    global _schema
    if _schema is None:
        _schema = Schema.from_resource(__package__, SCHEMA_RESOURCE)
    return _schema


def current() -> Settings:
    """The settings now. Raises `moxi.config.ConfigError` on a file that cannot be read."""
    return load(MODULE, schema())


def configured_projects() -> Path | None:
    """`claude.projects` when the file or its default sets it, else None."""
    return current()["claude.projects"]


def claude_account_dirs() -> tuple[str, ...]:
    """`claude.account_dirs` as configured, before environment-relative tilde expansion."""
    return tuple(current()["claude.account_dirs"])


def configured(key: str) -> Path | None:
    """A harness root `key` when the file or its default sets it, else None."""
    return current()[key]


def recent_s() -> int:
    """`list.recent_s`: how many seconds after its last change a session counts as active
    recently. Read at each call, so a change shows in the next list."""
    return current()["list.recent_s"]


def cut_list() -> Path | None:
    """`cut_list`: the cut list sessions' config names, or None when it names none."""
    return current()["cut_list"]
