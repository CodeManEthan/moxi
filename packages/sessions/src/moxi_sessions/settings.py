"""sessions' config, read through `moxi.config` at each use.

Root settings such as `claude.projects`, `codex.sessions` and `opencode.database` name the
first root read when the caller hands none in. Unset, each is the harness's own default in
the reading process's environment. The retired `claude.account_dirs` key is left out with
the fix to move its folders to the core `accounts` list.
`guard.transcript_read` is the transcript-read guard's switch
(`moxi_sessions.readguard`), off by default, and `guard.transcript_read_escapes` names the
`moxi` verbs that guard lets through (`["sessions"]` by default). `list.recent_s` is how
many seconds after its last change a session counts as active recently in a list (3600 by
default). `cowork.enabled` (false by default) switches Claude Desktop's local Cowork roots
on, and `cowork.desktop_dirs` replaces the per-system Desktop data folders when non-empty.
`cloud.enabled` (false by default) turns on pulling cloud Claude Code sessions'
transcripts; `cloud.settle_days`, `cloud.pull_wait_s` and `cloud.keep_days` bound the pulls
and the store. `check_text` refuses a negative `cloud.keep_days` when the file is written.
`uploads.max_file_mib` (2048) is the largest file an upload takes, a zip counted packed,
and `uploads.max_read_mib` (8192) the most one upload reads (`moxi_sessions.uploads`).
`cut_list` names a cut list (`moxi_sessions.cutlist`), empty by default.
"""

from __future__ import annotations

from pathlib import Path

from moxi import config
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


def configured(key: str) -> Path | None:
    """A harness root `key` when the file or its default sets it, else None."""
    return current()[key]


def recent_s() -> int:
    """`list.recent_s`: how many seconds after its last change a session counts as active
    recently. Read at each call, so a change shows in the next list."""
    return current()["list.recent_s"]


KEEP_DAYS = "cloud.keep_days"


def check_text(text: str) -> None:
    """Check a complete sessions config file. Raises `ConfigError` on a refusal: a negative
    `cloud.keep_days`, which would mean no limit a person could want."""
    settings = config.check_text(MODULE, schema(), text)
    value = settings[KEEP_DAYS]
    if isinstance(value, int) and not isinstance(value, bool) and value < 0:
        raise config.ConfigError(settings.file, KEEP_DAYS,
                                 f"is {value}, a negative number of days",
                                 "set it to 0 (keep every copy) or a whole number of days, "
                                 "1 or more")


def cloud_enabled() -> bool:
    """`cloud.enabled`: whether cloud sessions' transcripts are pulled."""
    return current()["cloud.enabled"]


def cloud_limits() -> tuple[int, int, int]:
    """`cloud.pull_wait_s`, `cloud.settle_days` and `cloud.keep_days` (a negative
    `keep_days` reads as 0)."""
    now = current()
    return now["cloud.pull_wait_s"], now["cloud.settle_days"], max(0, now[KEEP_DAYS])


def cut_list() -> Path | None:
    """`cut_list`: the cut list sessions' config names, or None when it names none."""
    return current()["cut_list"]
