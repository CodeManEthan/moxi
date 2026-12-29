"""The `exports` table: one row per export, kept in notes' own `exports.toml`.

Each row names a notes folder to export and the git clone of the private repo it goes
to. `moxi config set notes exports.<name> '{ clone = "~/exports/api-notes" }'` sets one
row whole and `unset` removes it; `moxi config notes` lists them. The announcement's
`CONFIG_TABLES` names `TABLE`, the hook `moxi.config` describes.

A row's keys:

- `folder` (string, `""`): the notes folder, relative to the notes root. Empty means the
  notes folder of the project whose projects key is the row's name, read at each use.
- `clone` (path, required): a git clone of the export's private repo; notes writes its
  whole work tree.
- `url` (string, `""`): for an export on your own git server, the HTTPS URL a session
  clones it from; empty means the clone's `origin` when that is HTTPS.
- `include_binaries` (bool): take binary files too; when left out, the module key
  `export.include_binaries` decides (`binaries_default`).
- `max_file_mib` (int): the largest file the export takes, in MiB; 0 sets no limit of
  the row's own. When left out, the module key `export.max_file_mib` decides
  (`max_file_bytes`).
- `exclude` (list of globs, `[]`): paths under the folder to leave out.
- `listed` (bool, `true`): whether the row is in the catalogue every export carries.

A row is refused at set when its name is not a lowercase key or is `list`, `land` or
`waiting`; its folder is empty and no projects key names it; the folder breaks the folder
rule (`dir_problem`) or is outside the notes root; its clone is inside the notes root, is
another row's clone, or is not a git work tree's top; or `url` is set and is not an
`https://` URL. `rows()` reads every row and never refuses one: a row that breaks a rule
carries `problem`, since a projects row's notes folder can change after the row is set.

The folder rule: a project's notes folder never is, or holds, the notes root, the base
(the root joined with `prefix`), topics or the inbox, since each of those holds many
projects' notes.
"""

from __future__ import annotations

import os
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from moxi.config import ConfigError

from . import resolve
from . import settings as _settings

#: The table's name in notes' `CONFIG_TABLES` and in `moxi config`.
NAME = "exports"
#: The file under notes' config folder that holds the rows.
FILE = "exports.toml"
#: The keys a row may hold.
KEYS = ("folder", "clone", "url", "include_binaries", "max_file_mib", "exclude", "listed")
#: Names no row may take: they are `moxi notes export`'s own words.
RESERVED = ("list", "land", "waiting")
_ROW_NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")

TITLE = "Exports"
LINE = ("One row per export: a notes folder copied, judged and pushed to a private repo "
        "of its own. Set a row whole: { clone = \"~/exports/api-notes\" }.")
APPLIES = "Applies at the next export."


@dataclass(frozen=True)
class Row:
    """One row as `rows()` reads it. `folder` is the folder as set (relative, `/`
    separators, `""` for a projects key's folder); `clone` has `~` expanded;
    `include_binaries` and `max_file_mib` are None when the row leaves them to the module
    keys. `problem` says what is wrong with the row, or None."""

    name: str
    folder: str = ""  # noqa: MX3 -- the row key `folder`, as set
    clone: str = ""
    url: str = ""
    include_binaries: bool | None = None
    max_file_mib: int | None = None
    exclude: tuple[str, ...] = ()
    listed: bool = True
    problem: str | None = None
    raw: dict = field(default_factory=dict, compare=False)


def path(env: Mapping[str, str] | None = None) -> Path:
    """The file that holds the table."""
    from moxi.paths import Layout

    return Layout(_settings.MODULE).config_dir(env) / FILE


def binaries_default(settings=None) -> bool:
    """Whether a row that doesn't say takes binary files: the module key
    `export.include_binaries`, the one place that default is read."""
    if settings is None:
        settings = _settings.read().settings
    return bool(settings["export.include_binaries"])


def takes_binaries(row: Row, settings=None) -> bool:
    """Whether `row` takes binary files."""
    if row.include_binaries is not None:
        return row.include_binaries
    return binaries_default(settings)


def max_file_bytes(row: Row, settings=None) -> int | None:
    """The size in bytes above which `row`'s export leaves a file out, or None for no
    limit of the export's own: the row's `max_file_mib`, else the module key
    `export.max_file_mib`, 0 in either meaning none."""
    mib = row.max_file_mib
    if mib is None:
        if settings is None:
            settings = _settings.read().settings
        mib = _settings.export_max_file_mib(settings[_settings.EXPORT_MAX_FILE_MIB],
                                            getattr(settings, "file", None))
    return mib * 1024 * 1024 if mib else None


# -- reading ----------------------------------------------------------------------------

def _read_file(file: Path) -> dict:
    try:
        text = file.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise ConfigError(str(file), None, f"can't be read ({exc.strerror})",
                          "make the file readable") from None
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(str(file), None, f"is not valid TOML ({exc})",
                          "correct the file, or remove it to start the table again") from None
    return data


def rows(env: Mapping[str, str] | None = None, *, places=None) -> list[Row]:
    """Every row, by name, each checked: a row that breaks a rule carries `problem`.
    Raises `ConfigError` when the file can't be read."""
    data = _read_file(path(env))
    places = places or _settings.read()
    out: list[Row] = []
    for name in sorted(data):
        value = data[name]
        try:
            fields = _fields(name, value)
        except ValueError as exc:
            out.append(Row(name=name, problem=str(exc),
                           raw=value if isinstance(value, dict) else {}))
            continue
        out.append(Row(name=name, raw=dict(value), **fields))
    checked = []
    for row in out:
        if row.problem is None:
            others = [r for r in out if r.name != row.name]
            problem = row_problem(row, places, others)
            if problem:
                row = Row(**{**_as_kwargs(row), "problem": problem})
        checked.append(row)
    return checked


def find(name: str, env: Mapping[str, str] | None = None, *, places=None) -> Row | None:
    """The row named `name`, or None."""
    for row in rows(env, places=places):
        if row.name == name:
            return row
    return None


def _as_kwargs(row: Row) -> dict:
    return {"name": row.name, "folder": row.folder, "clone": row.clone, "url": row.url,
            "include_binaries": row.include_binaries,
            "max_file_mib": row.max_file_mib, "exclude": row.exclude,
            "listed": row.listed, "problem": row.problem, "raw": row.raw}


def _fields(name: str, value) -> dict:
    """A row's value as `Row` fields; `ValueError` naming what is wrong with its shape."""
    if not isinstance(value, dict):
        raise ValueError("a row is a table, such as { clone = \"~/exports/api-notes\" }")
    unknown = sorted(set(value) - set(KEYS))
    if unknown:
        raise ValueError(f"{', '.join(unknown)} is not a row key; a row takes "
                         f"{', '.join(KEYS)}")
    out: dict = {}
    for key in ("folder", "clone", "url"):
        item = value.get(key, "")
        if not isinstance(item, str):
            raise ValueError(f"{key} is a string")
        out[key] = item
    if not out["clone"].strip():
        raise ValueError("clone is required: the folder of a git clone of the export's "
                         "private repo")
    out["clone"] = os.path.normpath(os.path.expanduser(out["clone"]))
    rel_dir = out["folder"].strip()
    if rel_dir[:1] in ("/", "\\", "~") or re.match(r"^[A-Za-z]:", rel_dir):
        raise ValueError(f"folder {rel_dir!r} is absolute; give it relative to the notes "
                         "root, such as work/api")
    out["folder"] = _plain_dir(rel_dir)
    if "include_binaries" in value:
        if not isinstance(value["include_binaries"], bool):
            raise ValueError("include_binaries is true or false")
        out["include_binaries"] = value["include_binaries"]
    if "max_file_mib" in value:
        limit = value["max_file_mib"]
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
            raise ValueError("max_file_mib is a whole number of MiB, or 0 for no limit")
        out["max_file_mib"] = limit
    exclude = value.get("exclude", [])
    if not isinstance(exclude, list) or not all(isinstance(x, str) and x for x in exclude):
        raise ValueError("exclude is a list of globs, such as [\"designs/*/versions/**\"]")
    out["exclude"] = tuple(exclude)
    listed = value.get("listed", True)
    if not isinstance(listed, bool):
        raise ValueError("listed is true or false")
    out["listed"] = listed
    return out


def _plain_dir(rel_dir: str) -> str:
    """`rel_dir` with `/` separators and no empty or `.` parts."""
    parts = [p for p in re.split(r"[\\/]+", rel_dir.strip()) if p not in ("", ".")]
    return "/".join(parts)


# -- the checks -------------------------------------------------------------------------

def name_problem(name: str) -> str | None:
    """Why `name` can't name a row, or None."""
    if not _ROW_NAME.fullmatch(name):
        return (f"{name!r} is not a row name: lowercase letters, digits, '-' and '_', "
                "starting with a letter or digit")
    if name in RESERVED:
        return f"{name!r} is a word of moxi notes export, so no row may take it"
    return None


def dir_problem(row_dir, places) -> str | None:
    """Why the notes folder `row_dir` (absolute) breaks the folder rule, or None."""
    if not resolve.under(row_dir, places.root):
        return f"the folder {row_dir} is outside the notes root {places.root}"
    for label, held in (("the notes root", places.root), ("the base", places.base),
                        ("topics", places.topics), ("the inbox", places.inbox)):
        if resolve.under(held, row_dir):
            what = "is" if resolve.same(held, row_dir) else "holds"
            return (f"the folder {row_dir} {what} {label}, which holds many projects' "
                    "notes")
    return None


def _project_dir(name: str):
    """(the notes folder of the project whose key is `name`, why there is none)."""
    import moxi.modules

    if not moxi.modules.available("projects"):
        return None, "folder is empty and projects is not installed, so no project names it"
    found = moxi.modules.load("projects", interface=1)
    if not found.ok:
        return None, f"folder is empty and projects can't be loaded: {found.reason}"
    try:
        project = found.api.get(name)
    except found.api.NotFound:
        return None, f"folder is empty and no projects key is {name!r}"
    except found.api.Unreadable as exc:
        return None, f"folder is empty and projects can't be read: {exc}"
    return project_notes(project), None


def project_notes(project):
    """A projects row's notes folder, absolute, or None."""
    if project.notes_root:
        return Path(os.path.normpath(os.path.expanduser(project.notes_root)))
    return resolve.notes_root_for(project.root, project.kind, project.key)


def notes_dir_of(row: Row, places) -> tuple[Path | None, str | None]:
    """(the row's notes folder, absolute; why it has none)."""
    if row.folder:
        if ".." in row.folder.split("/"):
            return None, f"folder {row.folder!r} climbs out of the notes root with .."
        return places.root.joinpath(*row.folder.split("/")), None
    found, why = _project_dir(row.name)
    if found is None:
        return None, why or f"projects gives {row.name!r} no notes folder"
    return found, None


def claimed_dir(row: Row, places) -> Path | None:
    """The notes folder `row` names, absolute, whatever its `problem`, or None when it
    names none that can be found. A row whose shape is wrong is read for the `folder` it
    gives. Every other row's export leaves this folder out."""
    given = row.raw.get("folder") if isinstance(row.raw, dict) else None
    if row.problem and not row.folder and isinstance(given, str) and given.strip():
        given = given.strip()
        if given[:1] in ("/", "\\", "~") or re.match(r"^[A-Za-z]:", given):
            return Path(os.path.normpath(os.path.expanduser(given)))
        row = replace(row, folder=_plain_dir(given))
    row_dir, _ = notes_dir_of(row, places)
    return row_dir


def relative(row_dir, places) -> str | None:
    """`row_dir` relative to the notes root, `/` separated, or None when outside."""
    parts = resolve.below(row_dir, places.root)
    return None if parts is None else "/".join(parts)


def _git_top(clone: str) -> str | None:
    from moxi_repo.api import git

    try:
        done = git(clone, "rev-parse", "--path-format=absolute", "--show-toplevel")
    except OSError:
        return None
    if done.returncode != 0:
        return None
    return done.stdout.strip() or None


def clone_problem(clone: str, places, others) -> str | None:
    """Why `clone` can't be a row's clone, or None."""
    if not os.path.isabs(clone):
        return f"clone {clone!r} is a relative path; give an absolute one, or one with ~"
    if resolve.under(clone, places.root):
        return f"clone {clone} is inside the notes root {places.root}"
    for other in others:
        if other.clone and resolve.same(other.clone, clone):
            return f"clone {clone} is already row {other.name}'s clone"
    if not os.path.isdir(clone):
        return f"clone {clone} is not a folder; clone the export's private repo there first"
    top = _git_top(clone)
    if top is None or not resolve.same(top, clone):
        return f"clone {clone} is not the top of a git work tree"
    return None


def row_problem(row: Row, places, others) -> str | None:
    """Why `row` breaks a rule, or None. `others` are the table's other rows."""
    problem = name_problem(row.name)
    if problem:
        return problem
    row_dir, why = notes_dir_of(row, places)
    if row_dir is None:
        return why
    problem = dir_problem(row_dir, places)
    if problem:
        return problem
    if row.url and not row.url.startswith("https://"):
        return f"url {row.url!r} is not an https:// URL"
    return clone_problem(row.clone, places, others)


# -- the hook moxi config calls ---------------------------------------------------------

def _parse(value) -> dict:
    if isinstance(value, dict):
        return value
    if not isinstance(value, str):
        raise ValueError("give the row as a TOML inline table")
    try:
        return tomllib.loads(f"row = {value}")["row"]
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"is not a TOML inline table ({exc})") from None


def _toml_ready(fields: dict) -> dict:
    """The row's value as written: only the keys it set, in `KEYS` order."""
    return {key: fields[key] for key in KEYS if key in fields}


@dataclass(frozen=True)
class Table:
    """The hook for the exports table (see `moxi.config`)."""

    title: str = TITLE
    line: str = LINE
    applies: str = APPLIES

    def file(self, env: Mapping[str, str]) -> Path:
        return path(env)

    def keys(self, env: Mapping[str, str]) -> list[dict]:
        out = []
        for row in rows(env):
            out.append({"name": row.name, "type": "table", "doc": _doc(row),
                        "value": row.raw, "source": "file", "refused": row.problem})
        return out

    def change(self, row: str, op: str, value: object = None, *, by: str,
               env: Mapping[str, str]) -> tuple[bool, list[str]]:
        from moxi import files

        file = path(env)
        problem = name_problem(row)
        if op == "set" and problem:
            raise ConfigError(str(file), row, problem, "give a name such as api")
        new = None
        if op == "set":
            try:
                given = _parse(value)
                fields = _fields(row, given)
            except ValueError as exc:
                raise ConfigError(str(file), row, str(exc),
                                  "set the row as { clone = \"~/exports/api-notes\" }"
                                  ) from None
            places = _settings.read()
            others = [r for r in rows(env, places=places) if r.name != row]
            checked = Row(name=row, raw=dict(given), **fields)
            problem = row_problem(checked, places, others)
            if problem:
                raise ConfigError(str(file), row, problem, "change the row and set it again")
            new = _toml_ready(given)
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


class _Unchanged(Exception):
    """Raised inside the edit block when a change would change nothing."""


def _plain(item):
    unwrap = getattr(item, "unwrap", None)
    return unwrap() if unwrap is not None else item


def _doc(row: Row) -> str:
    shown = row.folder or f"the notes folder of project {row.name}"
    return f"Exports {shown} to the clone {row.clone or '(none)'}."


TABLE = Table()


__all__ = ["NAME", "FILE", "KEYS", "RESERVED", "Row", "Table", "TABLE", "path", "rows",
           "find", "binaries_default", "takes_binaries", "max_file_bytes", "name_problem",
           "dir_problem",
           "notes_dir_of", "claimed_dir", "project_notes", "relative", "clone_problem",
           "row_problem"]
