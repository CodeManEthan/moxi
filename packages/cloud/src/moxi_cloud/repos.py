"""The `repos` table: one row per project repo, kept in cloud's own `repos.toml`.

A row is named by the project repo's GitHub `owner/name` and holds only what no other
module knows about that project. `moxi config set cloud repos.acme/api '{ memory_repo =
"acme/api-memory" }'` sets that one row whole and leaves every other row alone; `unset`
removes it; `moxi config cloud` lists them. The announcement's `CONFIG_TABLES` names
`TABLE`, the hook `moxi.config` describes.

A row's keys, each optional:

- `memory_repo`: `owner/name` of the repo that holds this project's memory export;
- `environment`: the cloud environment's name or id for this project's link, in place
  of the module key `environment`;
- `loadout_repo`: `owner/name` of the loadout repo for this project, in place of the
  module key `loadout_repo`;
- `sessions_repo`: `owner/name` of the repo that holds the project's past sessions, read
  by `moxi cloud past-sessions` (`moxi_cloud.past_sessions`); empty, the command is off;
- `sessions_folders`: a list of the project's folders on the computer where its sessions
  ran, each an absolute Linux, macOS or Windows path; a session belongs when the folder
  it was started in is one of them or inside one;
- `sessions_most`: the limit, the most sessions listed, the project's newest first: a
  whole number above 0; unset, `DEFAULT_MOST`.

A row that still holds `sessions_days`, the limit in days that `sessions_most` took the
place of, is set and read without failing, whatever its value, and its days count for
nothing; `replaced_line` gives the line that says so.

A row is refused at set when its name or a repo value is not `owner/name`, a value is not
of its key's type (`sessions_folders` a list of absolute paths, `sessions_most` a whole
number above 0, every other a string), or it holds another key. `rows()` reads every row and never refuses one: a row
that breaks a rule carries `problem`, and `find` returns it so its user can say so.
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from moxi import github
from moxi.config import ConfigError

from .settings import MODULE

#: The table's name in cloud's `CONFIG_TABLES` and in `moxi config`.
NAME = "repos"
#: The file under cloud's config folder that holds the rows.
FILE = "repos.toml"
#: The keys a row may hold.
KEYS = ("memory_repo", "environment", "loadout_repo", "sessions_repo", "sessions_folders",
        "sessions_most")
#: The keys that hold a repo, `owner/name`.
REPO_KEYS = ("memory_repo", "loadout_repo", "sessions_repo")
#: The limit of `moxi cloud past-sessions` where a row sets no `sessions_most`: the most
#: sessions it lists.
DEFAULT_MOST = 1000
#: A key a row may still hold, which counts for nothing, and the key that took its place.
REPLACED = {"sessions_days": "sessions_most"}

TITLE = "Project repos"
LINE = ("One row per project repo, named owner/name: its memory export repo, its cloud "
        "environment, its loadout repo and the repo of its past sessions. Set a row whole: "
        "{ memory_repo = \"acme/api-memory\" }.")
APPLIES = "Applies at the next moxi cloud script, start and doctor."


@dataclass(frozen=True)
class Row:
    """One project's row: its `owner/name` and what it sets, empty where it sets nothing."""

    name: str
    memory_repo: str = ""
    environment: str = ""  # noqa: MX3 -- the cloud environment's name, not an env mapping
    loadout_repo: str = ""
    sessions_repo: str = ""
    sessions_folders: tuple[str, ...] = ()  # noqa: MX3 -- the row key's name
    sessions_most: int | None = None
    raw: Mapping = field(default_factory=dict)
    problem: str | None = None


def path(env: Mapping[str, str] | None = None) -> Path:
    """The file that holds the table."""
    from moxi.paths import Layout

    return Layout(MODULE).config_dir(env) / FILE


def _read_file(file: Path) -> dict:
    try:
        text = file.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise ConfigError(str(file), None, f"can't be read ({exc.strerror})",
                          "make the file readable") from None
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(str(file), None, f"is not valid TOML ({exc})",
                          "correct the file, or remove it to start the table again"
                          ) from None


def row_problem(name: str, value: object) -> str | None:
    """Why row `name` holding `value` is refused, or None."""
    if not github.is_repo(name):
        return f"is not a project repo's {github.FORM}"
    if not isinstance(value, Mapping):
        return "is not a table"
    for key, item in value.items():
        if key in REPLACED:
            continue
        if key not in KEYS:
            return f"holds {key!r}; a row holds only {', '.join(KEYS)}"
        why = _value_problem(key, item)
        if why:
            return f"holds {key} = {item!r}, {why}"
    return None


def _value_problem(key: str, item: object) -> str | None:
    """Why `item` is no value of row key `key`, or None."""
    from .past_sessions import is_absolute

    if key == "sessions_folders":
        if not isinstance(item, list) or not all(isinstance(p, str) for p in item):
            return "which is not a list of folders"
        bad = next((p for p in item if not is_absolute(p)), None)
        if bad is not None:
            return (f"whose {bad!r} is not an absolute Linux, macOS or Windows path")
        return None
    if key == "sessions_most":
        if isinstance(item, bool) or not isinstance(item, int) or item < 1:
            return "which is not a whole number of sessions above 0"
        return None
    if not isinstance(item, str):
        return "which is not a string"
    if key in REPO_KEYS and item and not github.is_repo(item):
        return f"which is not {github.FORM}"
    return None


def _fields(value: object) -> dict:
    """The row fields of `value`'s keys whose values are of their key's type."""
    if not isinstance(value, Mapping):
        return {}
    out = {}
    for key, item in value.items():
        if key not in KEYS or _value_problem(key, item):
            continue
        out[key] = tuple(item) if key == "sessions_folders" else item
    return out


def most(row: Row) -> int:
    """The row's limit for past sessions, the most listed: its `sessions_most`, else the
    default."""
    return row.sessions_most or DEFAULT_MOST


def replaced_line(row: Row) -> str | None:
    """The line that says the row still holds a key another took the place of, and that
    it counts for nothing; None when it holds none."""
    held = [key for key in REPLACED if key in row.raw]
    if not held:
        return None
    return "; ".join(f"the repos row for {row.name} holds {key}, which no longer counts: "
                     f"{REPLACED[key]} took its place, the most sessions listed, newest "
                     f"first ({most(row)} now)" for key in held)


def rows(env: Mapping[str, str] | None = None) -> list[Row]:
    """Every row, in file order. Raises `ConfigError` when the file doesn't read."""
    out = []
    for name, value in _read_file(path(env)).items():
        why = row_problem(name, value)
        fields = _fields(value)
        out.append(Row(name=name, raw=dict(value) if isinstance(value, Mapping) else {},
                       problem=why, **fields))
    return out


def find(repo: str, env: Mapping[str, str] | None = None) -> Row | None:
    """The row for project repo `repo`, or None. GitHub names are matched without case."""
    for row in rows(env):
        if row.name.lower() == repo.lower():
            return row
    return None


def _parse(value) -> dict:
    if isinstance(value, dict):
        return value
    if not isinstance(value, str):
        raise ValueError("give the row as a TOML inline table")
    try:
        return tomllib.loads(f"row = {value}")["row"]
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"is not a TOML inline table ({exc})") from None


def _plain(item):
    unwrap = getattr(item, "unwrap", None)
    return unwrap() if unwrap is not None else item


class _Unchanged(Exception):
    """Raised inside the edit block when a change would change nothing."""


def _doc(row: Row) -> str:
    def shown(value) -> str:
        return ", ".join(value) if isinstance(value, tuple) else str(value)

    parts = [f"{key} {shown(getattr(row, key))}" for key in KEYS if getattr(row, key)]
    return f"Project {row.name}: " + (", ".join(parts) if parts else "nothing set") + "."


@dataclass(frozen=True)
class Table:
    """The hook for the repos table (see `moxi.config`)."""

    title: str = TITLE
    line: str = LINE
    applies: str = APPLIES

    def file(self, env: Mapping[str, str]) -> Path:
        return path(env)

    def keys(self, env: Mapping[str, str]) -> list[dict]:
        return [{"name": row.name, "type": "table", "doc": _doc(row), "value": row.raw,
                 "source": "file", "refused": row.problem} for row in rows(env)]

    def change(self, row: str, op: str, value: object = None, *, by: str,
               env: Mapping[str, str]) -> tuple[bool, list[str]]:
        from moxi import files

        file = path(env)
        new = None
        if op == "set":
            try:
                new = _parse(value)
            except ValueError as exc:
                raise ConfigError(str(file), row, str(exc),
                                  "set the row as { memory_repo = \"acme/api-memory\" }"
                                  ) from None
            why = row_problem(row, new)
            if why:
                raise ConfigError(str(file), row, why, "change the row and set it again")
            new = {key: new[key] for key in (*KEYS, *REPLACED) if key in new}
        if op != "set" and not file.exists():
            return False, []
        file.parent.mkdir(parents=True, exist_ok=True)
        try:
            with files.edit_toml(file) as doc:
                if op == "set":
                    if row in doc and _plain(doc[row]) == new:
                        raise _Unchanged
                    doc[row] = new
                else:
                    if row not in doc:
                        raise _Unchanged
                    del doc[row]
        except _Unchanged:
            return False, []
        return True, []


TABLE = Table()


__all__ = ["APPLIES", "DEFAULT_MOST", "FILE", "KEYS", "LINE", "NAME", "REPLACED", "REPO_KEYS",
           "Row", "TABLE", "TITLE", "Table", "find", "most", "path", "replaced_line",
           "row_problem", "rows"]
