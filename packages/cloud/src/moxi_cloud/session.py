"""The session record: what a cloud session's VM knows of itself, in cloud's
`session.toml` beside its config file.

The setup script writes the file in the VM (`made`, `loadout_path`), and `moxi cloud
setup` adds `project` once it has worked the project out; on the user's machine there is
none. Its keys, each a string:

- `made`: when `moxi cloud script` printed the script, ISO 8601 in UTC;
- `loadout_path`: the loadout folder's path inside its repo, `/`-separated, empty at the
  repo's top;
- `project`: the session's project repo, `owner/name`, kept once recorded.
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from moxi import github
from .settings import MODULE

#: The file under cloud's config folder.
FILE = "session.toml"
#: Claude Code's variable that is `true` in a cloud session's VM and never on your
#: machine.
REMOTE_ENV = "CLAUDE_CODE_REMOTE"


@dataclass(frozen=True)
class Record:
    """The session record as read; each key empty when the file doesn't set it."""

    made: str = ""
    loadout_path: str = ""
    project: str = ""
    no_own_notes: bool = False


def path(env: Mapping[str, str] | None = None) -> Path:
    """The session record's file."""
    from moxi.paths import Layout

    return Layout(MODULE).config_dir(env) / FILE


def read(env: Mapping[str, str] | None = None) -> Record:
    """The record. A missing file is an empty record; one that can't be read or parsed
    raises `OSError` or `tomllib.TOMLDecodeError`. A `project` that isn't `owner/name`
    reads as empty."""
    try:
        text = path(env).read_text(encoding="utf-8")
    except FileNotFoundError:
        return Record()
    data = tomllib.loads(text)

    def get(key: str) -> str:
        value = data.get(key, "")
        return value if isinstance(value, str) else ""

    project = get("project")
    return Record(made=get("made"), loadout_path=get("loadout_path").strip("/"),
                  project=project if github.is_repo(project) else "",
                  no_own_notes=data.get("no_own_notes") is True)


def record_no_own_notes(env: Mapping[str, str] | None = None) -> None:
    """Record the launch choice to leave the project's own notes out."""
    from moxi import files

    file = path(env)
    file.parent.mkdir(parents=True, exist_ok=True)
    with files.edit_toml(file) as doc:
        doc["no_own_notes"] = True


def record_project(repo: str, env: Mapping[str, str] | None = None) -> None:
    """Write `repo` as the session's project, keeping the file's other keys."""
    from moxi import files

    file = path(env)
    file.parent.mkdir(parents=True, exist_ok=True)
    with files.edit_toml(file) as doc:
        doc["project"] = repo


__all__ = ["FILE", "REMOTE_ENV", "Record", "path", "read", "record_no_own_notes",
           "record_project"]
