"""The `repos` table: one row per project repo, kept in cloud's own `repos.toml`.

A row is named by the project repo's GitHub `owner/name` and holds only what no other
module knows about that project. `moxi config set cloud repos.acme/api '{ memory_repo =
"acme/api-memory" }'` sets that one row whole and leaves every other row alone; `unset`
removes it; `moxi config cloud` lists them. The announcement's `CONFIG_TABLES` names
`TABLE`, the hook `moxi.config` describes.

A row's keys, each a string and each optional:

- `memory_repo`: `owner/name` of the repo that holds this project's memory export;
- `environment`: the cloud environment's name or id for this project's link, in place
  of the module key `environment`;
- `loadout_repo`: `owner/name` of the loadout repo for this project, in place of the
  module key `loadout_repo`.

A row is refused at set when its name or a repo value is not `owner/name`, a value is not
a string, or it holds another key. `rows()` reads every row and never refuses one: a row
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
KEYS = ("memory_repo", "environment", "loadout_repo")
#: The keys that hold a repo, `owner/name`.
REPO_KEYS = ("memory_repo", "loadout_repo")

TITLE = "Project repos"
LINE = ("One row per project repo, named owner/name: its memory export repo, its cloud "
        "environment and its loadout repo. Set a row whole: { memory_repo = "
        "\"acme/api-memory\" }.")
APPLIES = "Applies at the next moxi cloud script, start and doctor."


@dataclass(frozen=True)
class Row:
    """One project's row: its `owner/name` and what it sets, empty where it sets nothing."""

    name: str
    memory_repo: str = ""
    environment: str = ""  # noqa: MX3 -- the cloud environment's name, not an env mapping
    loadout_repo: str = ""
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
        if key not in KEYS:
            return f"holds {key!r}; a row holds only {', '.join(KEYS)}"
        if not isinstance(item, str):
            return f"holds {key} = {item!r}, which is not a string"
        if key in REPO_KEYS and item and not github.is_repo(item):
            return f"holds {key} = {item!r}, which is not {github.FORM}"
    return None


def rows(env: Mapping[str, str] | None = None) -> list[Row]:
    """Every row, in file order. Raises `ConfigError` when the file doesn't read."""
    out = []
    for name, value in _read_file(path(env)).items():
        why = row_problem(name, value)
        fields = ({k: v for k, v in value.items() if k in KEYS and isinstance(v, str)}
                  if isinstance(value, Mapping) else {})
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
    parts = [f"{key} {getattr(row, key)}" for key in KEYS if getattr(row, key)]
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
            new = {key: new[key] for key in KEYS if key in new}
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


__all__ = ["APPLIES", "FILE", "KEYS", "LINE", "NAME", "REPO_KEYS", "Row", "TABLE", "TITLE",
           "Table", "find", "path", "row_problem", "rows"]
